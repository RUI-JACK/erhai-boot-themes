/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* purrr-boot cat sketchbook graphical boot picker renderer for UniXNU. */
#include "Internal.h"
#include "PickerLogic.h"
#include "BootHandoff.h"
#include "PickerAssets.h"

#define PIX3(r, g, b)  { (b), (g), (r), 0 }
#define PIX(...)       PIX3 (__VA_ARGS__)

#define PR_SLOT_MAX   420U
#define PR_ROW_MAX    1024U

enum {
  P_TRANSP = 0,
  P_BG     = 1,
  P_INK    = 2,
  P_INKM   = 3,
  P_INKS   = 4,
  P_SOFT   = 5,
  P_BLUSH  = 6,
  P_CUSH   = 7,
};

STATIC CONST EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mPal[8] = {
  PIX (PURRR_RGB_BG),       /* 0: transparent fallback */
  PIX (PURRR_RGB_BG),       /* 1: opaque cat body fill */
  PIX (PURRR_RGB_INK),      /* 2: ink 100% */
  PIX (PURRR_RGB_INK_MID),  /* 3: ink 65% AA */
  PIX (PURRR_RGB_INK_SOFT), /* 4: ink 30% AA */
  PIX (PURRR_RGB_SOFT),     /* 5: soft (zzz, blanket, seam) */
  PIX (PURRR_RGB_BLUSH),    /* 6: rosy blush cheeks */
  PIX (PURRR_RGB_CUSHION),  /* 7: cozy cushion fill */
};
STATIC CONST EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mAccent = PIX (PURRR_RGB_ACCENT);

STATIC struct picker_layout           mLay;
STATIC BOOLEAN                        mActive;
STATIC UINT8                          mLang;
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mSlotBuf[PR_SLOT_MAX * PR_SLOT_MAX];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mRowBuf[PR_ROW_MAX];

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL Blend2 (
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg, UINT8 A)
{
  if (A == 0 || A >= 3)
    return (A == 0) ? Bg : Fg;
  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){
    (UINT8)((Fg.Blue * A + Bg.Blue * (3 - A) + 1) / 3),
    (UINT8)((Fg.Green * A + Bg.Green * (3 - A) + 1) / 3),
    (UINT8)((Fg.Red * A + Bg.Red * (3 - A) + 1) / 3), 0
  };
}

STATIC VOID FillRect (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN X, UINTN Y, UINTN W, UINTN H,
                      EFI_GRAPHICS_OUTPUT_BLT_PIXEL C)
{
  if (X >= mLay.w || Y >= mLay.h || W == 0 || H == 0)
    return;
  W = (W > mLay.w - X) ? (mLay.w - X) : W;
  H = (H > mLay.h - Y) ? (mLay.h - Y) : H;
  Gop->Blt (Gop, &C, EfiBltVideoFill, 0, 0, X, Y, W, H, 0);
}

/* Blend an indexed 3-bit palette pixel onto an existing destination pixel (keeps AA smooth on cushions!). */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL ShadePal3 (UINT8 Idx, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Under)
{
  if (Idx == P_TRANSP)
    return Under;
  if (Idx == P_INKM)
    return Blend2 (mPal[P_INK], Under, 2U);
  if (Idx == P_INKS)
    return Blend2 (mPal[P_INK], Under, 1U);
  return mPal[Idx];
}

/* Stream large 3-bit RLE artwork (top-left purrr badge or bottom-right napping kitty) row-by-row over bg. */
STATIC VOID BlitPal3RowByRow (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H, CONST UINT8 *Rle)
{
  if (W == 0U || H == 0U || W > PR_ROW_MAX || X0 + W > mLay.w || Y0 + H > mLay.h)
    return;
  UINTN  RunLeft = 0;
  UINT8  RunIdx  = 0;

  for (UINT32 y = 0; y < H; ++y) {
    for (UINT32 x = 0; x < W; ++x) {
      if (RunLeft == 0) {
        UINT8  b = *Rle++;
        RunLeft = (UINTN)(b >> 3) + 1U;
        RunIdx  = b & 7U;
      }
      RunLeft--;
      mRowBuf[x] = ShadePal3 (RunIdx, mPal[P_BG]);
    }
    Gop->Blt (Gop, mRowBuf, EfiBltBufferToVideo, 0, 0, X0, Y0 + y, W, 1, W * sizeof (mRowBuf[0]));
  }
}

/* Composite a 3-bit RLE asset into mSlotBuf at (OffX, OffY). */
STATIC VOID CompositePal3IntoSlot (
  UINT32 SlotW, UINT32 SlotH, UINT32 OffX, UINT32 OffY, UINT32 Iw, UINT32 Ih, CONST UINT8 *Rle)
{
  UINTN  Total = (UINTN)Iw * (UINTN)Ih;
  UINTN  i     = 0;
  while (i < Total) {
    UINT8  b   = *Rle++;
    UINTN  n   = (UINTN)(b >> 3) + 1U;
    UINT8  idx = b & 7U;
    while (n-- > 0 && i < Total) {
      if (idx != P_TRANSP) {
        UINT32  lx = OffX + (UINT32)(i % Iw);
        UINT32  ly = OffY + (UINT32)(i / Iw);
        if (lx < SlotW && ly < SlotH)
          mSlotBuf[ly * SlotW + lx] = ShadePal3 (idx, mSlotBuf[ly * SlotW + lx]);
      }
      i++;
    }
  }
}

/* 2-bit RLE glyph renderer (for confirmation dialogs & emergency boot error notices only). */
STATIC VOID BlitGlyphRle (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN X, UINTN Y, UINTN W, UINTN H,
                          CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg)
{
  UINTN  Total = W * H;
  if (Total == 0 || Total > ARRAY_SIZE (mSlotBuf) || X + W > mLay.w || Y + H > mLay.h)
    return;
  for (UINTN i = 0; i < Total; ) {
    UINT8                          b = *Rle++;
    UINTN                          n = (UINTN)(b >> 2) + 1U;
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  c = Blend2 (Fg, Bg, b & 3U);
    while (n-- > 0 && i < Total)
      mSlotBuf[i++] = c;
  }
  Gop->Blt (Gop, mSlotBuf, EfiBltBufferToVideo, 0, 0, X, Y, W, H, W * sizeof (mSlotBuf[0]));
}

STATIC CONST PICKER_GLYPH *FindGlyph (UINT16 Cp)
{
  UINTN  Lo = 0, Hi = PICKER_GLYPH_COUNT;
  while (Lo < Hi) {
    UINTN  Mid = Lo + (Hi - Lo) / 2;
    if (gPickerGlyphs[Mid].Cp == Cp)
      return &gPickerGlyphs[Mid];
    if (gPickerGlyphs[Mid].Cp < Cp)
      Lo = Mid + 1;
    else
      Hi = Mid;
  }
  return &gPickerGlyphs[0];
}

STATIC VOID DrawBand (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN Y, CONST CHAR16 *S,
                      EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  UINTN  MaxW = (mLay.w > PURRR_NAP_W + 240U) ? (mLay.w - PURRR_NAP_W - 180U) : mLay.w;
  FillRect (Gop, 0, Y, MaxW, PICKER_FONT_HEIGHT + 8, mPal[P_BG]);
  if (S != NULL && *S != 0) {
    UINTN  W = 0;
    for (CONST CHAR16 *p = S; *p != 0; ++p)
      W += FindGlyph (*p)->Adv;
    UINTN  X = (W < mLay.w) ? (mLay.w - W) / 2 : 0;
    for (; *S != 0; ++S) {
      CONST PICKER_GLYPH  *G = FindGlyph (*S);
      INTN                Gx = (INTN)X + G->Dx, Gy = (INTN)Y + 4 + G->Dy;
      if (G->W > 0 && G->H > 0 && Gx >= 0 && Gy >= 0 &&
          (UINTN)Gx + G->W <= mLay.w && (UINTN)Gy + G->H <= mLay.h)
        BlitGlyphRle (Gop, (UINTN)Gx, (UINTN)Gy, G->W, G->H, &gPickerGlyphRle[G->Off], Fg, mPal[P_BG]);
      X += G->Adv;
    }
  }
}

STATIC CONST CHAR16 *TrNotice (CONST CHAR16 *N)
{
  if (mLang != 0 && N != NULL)
    for (UINTN i = 0; i < PICKER_NOTICE_COUNT; ++i)
      if (StrCmp (N, gPickerNotices[i].En) == 0)
        return gPickerNotices[i].Zh;
  return N;
}

STATIC VOID DrawBanner (IN UNIXNU_UI *Ui, IN CONST UNIXNU_CONFIG *Config)
{
  CHAR16        Buf[160];
  CONST CHAR16  *Msg = NULL;

  if (Ui->Notice[0] != 0)
    Msg = TrNotice (Ui->Notice);
  else if (Config->Error[0] != 0 || Config->Notice[0] != 0) {
    UnicodeSPrintAsciiFormat (Buf, sizeof (Buf), "%a", (Config->Error[0] != 0) ? Config->Error : Config->Notice);
    Msg = (Config->Error[0] != 0) ? Buf : TrNotice (Buf);
  }
  if (Msg != NULL && *Msg != 0)
    DrawBand (Ui->Gop, mLay.notice_y, Msg, mAccent);
}

STATIC BOOLEAN IsUtil (CONST UNIXNU_ENTRY *E)
{
  if (E->Id != NULL && AsciiStriCmp (E->Id, BOOT_INSTALLER_ENTRY) == 0)
    return TRUE;
  return E->Type == UniXNUEntryAction && (E->Action == UniXNUActionReset ||
         E->Action == UniXNUActionShutdown || E->Action == UniXNUActionFastboot);
}

STATIC UINTN SlotIcon (CONST UNIXNU_CONFIG *Cfg, UINTN Idx)
{
  CONST UNIXNU_ENTRY  *E = &Cfg->Entries[Idx];
  if (E->Id != NULL && AsciiStriCmp (E->Id, BOOT_INSTALLER_ENTRY) == 0)
    return PickerUIconInstall;
  if (IsUtil (E))
    return (E->Action == UniXNUActionReset) ? PickerUIconReset :
           (E->Action == UniXNUActionShutdown) ? PickerUIconShutdown : PickerUIconFastboot;
  return (E->Id == NULL) ? PickerIconGeneric :
         (AsciiStriCmp (E->Id, "macos") == 0) ? PickerIconMacos :
         (AsciiStriCmp (E->Id, "linux") == 0) ? PickerIconLinux :
         (AsciiStriCmp (E->Id, "android") == 0) ? PickerIconAndroid : PickerIconGeneric;
}

VOID UniXNUUiPickerInit (IN UNIXNU_CONFIG *Config, OUT UNIXNU_UI *Ui)
{
  mActive = FALSE;
  mLang   = (Config->Lang != 0) ? 1 : 0;
  if (Ui->Mode != UniXNUUiGraphics || Ui->Gop == NULL || Ui->Portrait)
    return;
  pkr_u32  Mask = 0U;
  for (UINTN i = 0; i < Config->EntryCount && i < PICKER_MAX_SLOTS; ++i) {
    if (Config->Entries[i].Type == UniXNUEntryAction &&
        (Config->Entries[i].Action == UniXNUActionTools || Config->Entries[i].Action == UniXNUActionExit))
      return;
    if (IsUtil (&Config->Entries[i]))
      Mask |= (1U << i);
  }
  if (picker_compute_layout (Ui->Width, Ui->Height, (pkr_u32)Config->EntryCount, Mask, &mLay) != 0) {
    mActive         = TRUE;
    Ui->VisibleRows = mLay.count;
  }
}

BOOLEAN UniXNUUiPickerIsActive (IN CONST UNIXNU_UI *Ui)
{
  return mActive && Ui != NULL && Ui->Mode == UniXNUUiGraphics && Ui->Theme == UniXNUThemePicker;
}

VOID UniXNUUiPickerDrawEntry (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config, IN UINTN Index, IN BOOLEAN Selected)
{
  if (!UniXNUUiPickerIsActive (Ui) || Index >= mLay.count)
    return;
  CONST struct picker_slot  *S = &mLay.slots[Index];
  if (S->w == 0U || S->h == 0U || S->w > PR_SLOT_MAX || S->h > PR_SLOT_MAX)
    return;

  UINTN  Icon  = SlotIcon (Config, Index);
  UINTN  Total = (UINTN)S->w * (UINTN)S->h;

  /* 1. Fill slot canvas with sketchbook cream paper background */
  for (UINTN i = 0; i < Total; ++i)
    mSlotBuf[i] = mPal[P_BG];

  /* 2. Composite stitched cozy cat cushion underneath when selected */
  if (Selected) {
    if (S->kind == PICKER_SLOT_OS && S->w >= PURRR_CUSH_BIG_PX && S->h >= PURRR_CUSH_BIG_PX) {
      CompositePal3IntoSlot (S->w, S->h, (S->w - PURRR_CUSH_BIG_PX) / 2U, (S->h - PURRR_CUSH_BIG_PX) / 2U,
                             PURRR_CUSH_BIG_PX, PURRR_CUSH_BIG_PX, &gPickerIconRle[PURRR_CUSH_BIG_OFF]);
    } else if (S->kind == PICKER_SLOT_UTIL && S->w >= PURRR_CUSH_SM_PX && S->h >= PURRR_CUSH_SM_PX) {
      CompositePal3IntoSlot (S->w, S->h, (S->w - PURRR_CUSH_SM_PX) / 2U, (S->h - PURRR_CUSH_SM_PX) / 2U,
                             PURRR_CUSH_SM_PX, PURRR_CUSH_SM_PX, &gPickerIconRle[PURRR_CUSH_SM_OFF]);
    }
  }

  /* 3. Composite kitty icon on top of cushion / paper */
  if (S->kind == PICKER_SLOT_OS) {
    UINT32  Ox = (S->w > PICKER_OS_ICON_PX) ? (S->w - PICKER_OS_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_OS_ICON_PX) ? (S->h - PICKER_OS_ICON_PX) / 2U : 0U;
    CompositePal3IntoSlot (S->w, S->h, Ox, Oy, PICKER_OS_ICON_PX, PICKER_OS_ICON_PX,
                           &gPickerIconRle[gPickerOsIconOff[Icon]]);
  } else {
    UINT32  Ox = (S->w > PICKER_UT_ICON_PX) ? (S->w - PICKER_UT_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_UT_ICON_PX) ? (S->h - PICKER_UT_ICON_PX) / 2U : 0U;
    CompositePal3IntoSlot (S->w, S->h, Ox, Oy, PICKER_UT_ICON_PX, PICKER_UT_ICON_PX,
                           &gPickerIconRle[gPickerUtilIconOff[Icon]]);
  }

  /* 4. Single flicker-free GOP Blt */
  Ui->Gop->Blt (Ui->Gop, mSlotBuf, EfiBltBufferToVideo, 0, 0, S->x, S->y, S->w, S->h,
                S->w * sizeof (mSlotBuf[0]));
}

VOID UniXNUUiPickerDrawFrame (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config)
{
  if (!UniXNUUiPickerIsActive (Ui))
    return;

  /* 1. Warm sketchbook paper background */
  FillRect (Ui->Gop, 0, 0, mLay.w, mLay.h, mPal[P_BG]);

  /* 2. Top-left tiny cat head + "purrr" badge */
  if (mLay.w >= PURRR_BADGE_W + 200U && mLay.h >= PURRR_BADGE_H + 200U) {
    BlitPal3RowByRow (Ui->Gop, 140U, 128U, PURRR_BADGE_W, PURRR_BADGE_H,
                      &gPickerIconRle[PURRR_BADGE_OFF]);
  }

  /* 3. Bottom-right napping kitty on its striped blanket with floating z z Z */
  if (mLay.w >= PURRR_NAP_W + 160U && mLay.h >= PURRR_NAP_H + 160U) {
    UINT32  Nx = mLay.w - PURRR_NAP_W - 140U;
    UINT32  Ny = mLay.h - PURRR_NAP_H - 120U;
    BlitPal3RowByRow (Ui->Gop, Nx, Ny, PURRR_NAP_W, PURRR_NAP_H,
                      &gPickerIconRle[PURRR_NAP_OFF]);
  }

  /* 4. Emergency boot error notice only if one occurred */
  DrawBanner (Ui, Config);
}

VOID UniXNUUiPickerDrawStatus (IN UNIXNU_UI *Ui, IN UINTN Line, IN CONST CHAR16 *Text)
{
  if (!UniXNUUiPickerIsActive (Ui) || Line > 2)
    return;
  UINTN  Y[3] = { mLay.status_y, mLay.hint_y, mLay.notice_y };
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  C[3] = { mPal[P_INK], mPal[P_SOFT], mAccent };
  DrawBand (Ui->Gop, Y[Line], (Line == 2) ? TrNotice (Text) : Text, C[Line]);
}

VOID UniXNUUiPickerToggleLang (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config, IN UINTN Selected)
{
  (VOID)Ui;
  (VOID)Config;
  (VOID)Selected;
  mLang ^= 1U;
}

VOID UniXNUUiPickerDrawCountdown (IN UNIXNU_UI *Ui, IN CONST UNIXNU_CONFIG *Config, IN UINTN TargetIdx,
                                  IN BOOLEAN Terminal, IN BOOLEAN HasInput, IN INTN RemMs)
{
  (VOID)Config;
  (VOID)TargetIdx;
  (VOID)HasInput;
  if (!UniXNUUiPickerIsActive (Ui))
    return;
  if (Terminal && RemMs >= 0) {
    CHAR16  Buf[96];
    UINT32  S = (UINT32)((RemMs + 999) / 1000);
    UnicodeSPrint (Buf, sizeof (Buf), L"%s%u%s", gPickerStr[mLang][PICKER_STR_RECOV_PRE],
                   S, gPickerStr[mLang][PICKER_STR_RECOV_SUF]);
    DrawBand (Ui->Gop, mLay.status_y, Buf, mPal[P_INK]);
  }
}

INTN UniXNUUiPickerHitTest (IN UINT32 X, IN UINT32 Y)
{ return mActive ? (INTN)picker_hit_test (&mLay, X, Y) : -1; }

CONST CHAR16 *UniXNUUiPickerCancelStr (VOID)
{ return gPickerStr[mLang][PICKER_STR_CANCEL]; }
