/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* rEFInd-minimal inspired frosted-mist zero-text graphical boot picker renderer for UniXNU. */
#include "Internal.h"
#include "PickerLogic.h"
#include "BootHandoff.h"
#include "PickerAssets.h"

#define PIX(r, g, b)    { (b), (g), (r), 0 }

#define MN_MAX_W        4096U
#define MN_MAX_H        2560U
#define MN_SLOT_MAX     460U
#define MN_STRIP_H      16U

STATIC struct picker_layout           mLay;
STATIC BOOLEAN                        mActive;
STATIC UINT8                          mLang;
STATIC UINT8                          mXIdx[MN_MAX_W];
STATIC UINT16                         mXFrac[MN_MAX_W];
STATIC UINT8                          mYIdx[MN_MAX_H];
STATIC UINT16                         mYFrac[MN_MAX_H];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mSlotBuf[MN_SLOT_MAX * MN_SLOT_MAX];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mStripBuf[MN_MAX_W * MN_STRIP_H];

/* 4x4 Bayer matrix (0..15) for banding-free 24-bit gradient interpolation */
STATIC CONST UINT8  mBayer4[4][4] = {
  {  0,  8,  2, 10 },
  { 12,  4, 14,  6 },
  {  3, 11,  1,  9 },
  { 15,  7, 13,  5 },
};

STATIC VOID PrecomputeBgLut (VOID)
{
  UINT32  W  = mLay.w;
  UINT32  H  = mLay.h;
  UINT32  Gw = MINIMAL_BG_GRID_W - 1U;
  UINT32  Gh = MINIMAL_BG_GRID_H - 1U;

  for (UINT32 x = 0; x < W && x < MN_MAX_W; ++x) {
    UINT32  pos = (W > 1U) ? ((x * Gw * 256U) / (W - 1U)) : 0U;
    UINT32  idx = pos >> 8;
    UINT32  frc = pos & 255U;
    if (idx >= Gw) {
      idx = Gw - 1U;
      frc = 256U;
    }
    mXIdx[x]  = (UINT8)idx;
    mXFrac[x] = (UINT16)frc;
  }

  for (UINT32 y = 0; y < H && y < MN_MAX_H; ++y) {
    UINT32  pos = (H > 1U) ? ((y * Gh * 256U) / (H - 1U)) : 0U;
    UINT32  idx = pos >> 8;
    UINT32  frc = pos & 255U;
    if (idx >= Gh) {
      idx = Gh - 1U;
      frc = 256U;
    }
    mYIdx[y]  = (UINT8)idx;
    mYFrac[y] = (UINT16)frc;
  }
}

/* Bilinear + 4x4 Bayer-dithered sample of evanpurkhiser/rEFInd-minimal background.png */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL MinimalBgPixel (UINT32 X, UINT32 Y)
{
  UINT32       x0   = mXIdx[X];
  UINT32       fx   = mXFrac[X];
  UINT32       ifx  = 256U - fx;
  UINT32       y0   = mYIdx[Y];
  UINT32       fy   = mYFrac[Y];
  UINT32       ify  = 256U - fy;
  UINT32       row0 = y0 * MINIMAL_BG_GRID_W;
  UINT32       row1 = (y0 + 1U) * MINIMAL_BG_GRID_W;
  CONST UINT8  *p00 = &gMinimalBgGrid[(row0 + x0) * 3U];
  CONST UINT8  *p10 = &gMinimalBgGrid[(row0 + x0 + 1U) * 3U];
  CONST UINT8  *p01 = &gMinimalBgGrid[(row1 + x0) * 3U];
  CONST UINT8  *p11 = &gMinimalBgGrid[(row1 + x0 + 1U) * 3U];
  UINT32       w00  = ifx * ify;
  UINT32       w10  = fx * ify;
  UINT32       w01  = ifx * fy;
  UINT32       w11  = fx * fy;
  UINT32       dith = (UINT32)mBayer4[Y & 3U][X & 3U] << 12; /* exact 4x4 ordered dither in [0, 65536) */

  UINT32  r = (p00[0] * w00 + p10[0] * w10 + p01[0] * w01 + p11[0] * w11 + dith) >> 16;
  UINT32  g = (p00[1] * w00 + p10[1] * w10 + p01[1] * w01 + p11[1] * w11 + dith) >> 16;
  UINT32  b = (p00[2] * w00 + p10[2] * w10 + p01[2] * w01 + p11[2] * w11 + dith) >> 16;
  if (r > 255U) r = 255U;
  if (g > 255U) g = 255U;
  if (b > 255U) b = 255U;

  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){ (UINT8)b, (UINT8)g, (UINT8)r, 0 };
}

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL BlendAlpha255 (
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg, UINT32 A)
{
  if (A == 0U) return Bg;
  if (A >= 255U) return Fg;
  UINT32  Inv = 255U - A;
  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){
    (UINT8)((Fg.Blue * A + Bg.Blue * Inv + 127U) / 255U),
    (UINT8)((Fg.Green * A + Bg.Green * Inv + 127U) / 255U),
    (UINT8)((Fg.Red * A + Bg.Red * Inv + 127U) / 255U),
    0
  };
}

/* Composite a 2-bit alpha RLE icon into mSlotBuf with scaled max opacity (0..255). */
STATIC VOID CompositeRle2IntoSlot (
  UINT32 SlotW, UINT32 SlotH, UINT32 OffX, UINT32 OffY, UINT32 Iw, UINT32 Ih,
  CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, UINT32 MaxAlpha)
{
  UINTN  Total = (UINTN)Iw * (UINTN)Ih;
  UINTN  i     = 0;
  while (i < Total) {
    UINT8   b = *Rle++;
    UINTN   n = (UINTN)(b >> 2) + 1U;
    UINT32  a = b & 3U;
    if (a == 0U) {
      i += n;
      continue;
    }
    UINT32  Alpha = (a * MaxAlpha + 1U) / 3U;
    while (n-- > 0 && i < Total) {
      UINT32  lx = OffX + (UINT32)(i % Iw);
      UINT32  ly = OffY + (UINT32)(i / Iw);
      if (lx < SlotW && ly < SlotH)
        mSlotBuf[ly * SlotW + lx] = BlendAlpha255 (Fg, mSlotBuf[ly * SlotW + lx], Alpha);
      i++;
    }
  }
}

/* Frosted white circular pill matching rEFInd-minimal/selection_small.png with whisper-thin border */
STATIC VOID CompositeFrostedDisc (UINT32 SlotW, UINT32 SlotH, UINT32 Radius)
{
  INTN   Cx  = (INTN)(SlotW / 2U);
  INTN   Cy  = (INTN)(SlotH / 2U);
  INTN   R2  = (INTN)(Radius * Radius);
  INTN   Ro2 = (INTN)((Radius + 2U) * (Radius + 2U));
  INTN   Ri2 = (INTN)((Radius > 2U ? Radius - 2U : 0U) * (Radius > 2U ? Radius - 2U : 0U));
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  White = PIX (0xFF, 0xFF, 0xFF);
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Ring  = PIX (0x1A, 0x1D, 0x20);

  for (UINT32 y = 0; y < SlotH; ++y) {
    INTN  Dy  = (INTN)y - Cy;
    INTN  Dy2 = Dy * Dy;
    for (UINT32 x = 0; x < SlotW; ++x) {
      INTN  Dx = (INTN)x - Cx;
      INTN  D2 = Dx * Dx + Dy2;
      if (D2 <= R2) {
        EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = mSlotBuf[y * SlotW + x];
        Bg = BlendAlpha255 (White, Bg, 148U); /* crisp frosted translucent white glass */
        if (D2 >= Ri2)
          Bg = BlendAlpha255 (Ring, Bg, 44U); /* delicate inner hairline for bright areas */
        mSlotBuf[y * SlotW + x] = Bg;
      } else if (D2 < Ro2) {
        /* 1-2px soft edge AA */
        UINT32  Fade = (UINT32)(((Ro2 - D2) * 70U) / (Ro2 - R2));
        mSlotBuf[y * SlotW + x] = BlendAlpha255 (White, mSlotBuf[y * SlotW + x], Fade);
      }
    }
  }
}

STATIC CONST PICKER_GLYPH *FindGlyph (UINT16 Cp)
{
  UINTN  Lo = 0, Hi = PICKER_GLYPH_COUNT;
  while (Lo < Hi) {
    UINTN  Mid = Lo + (Hi - Lo) / 2;
    if (gPickerGlyphs[Mid].Cp == Cp) return &gPickerGlyphs[Mid];
    if (gPickerGlyphs[Mid].Cp < Cp) Lo = Mid + 1;
    else Hi = Mid;
  }
  return &gPickerGlyphs[0];
}

STATIC VOID BlitGlyphOnBg (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H,
  CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  if (W == 0U || H == 0U || W > MN_MAX_W || X0 + W > mLay.w || Y0 + H > mLay.h)
    return;
  UINTN  RunLeft = 0;
  UINT8  RunA    = 0;
  for (UINT32 y = 0; y < H; ++y) {
    UINT32  Sy = Y0 + y;
    for (UINT32 x = 0; x < W; ++x) {
      if (RunLeft == 0) {
        UINT8  b = *Rle++;
        RunLeft = (UINTN)(b >> 2) + 1U;
        RunA    = b & 3U;
      }
      RunLeft--;
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = MinimalBgPixel (X0 + x, Sy);
      mStripBuf[x] = (RunA == 0U) ? Bg : BlendAlpha255 (Fg, Bg, (UINT32)RunA * 85U);
    }
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, X0, Sy, W, 1, W * sizeof (mStripBuf[0]));
  }
}

STATIC VOID DrawBandOnBg (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN Y, CONST CHAR16 *S,
                          EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  UINT32  BandH = PICKER_FONT_HEIGHT + 8U;
  UINT32  BandX = (mLay.w > 2200U) ? (mLay.w - 2200U) / 2U : 0U;
  UINT32  BandW = mLay.w - 2U * BandX;
  if (Y + BandH > mLay.h || BandW > MN_MAX_W)
    return;
  for (UINT32 dy = 0; dy < BandH; ++dy) {
    UINT32  Sy = (UINT32)Y + dy;
    for (UINT32 dx = 0; dx < BandW; ++dx)
      mStripBuf[dx] = MinimalBgPixel (BandX + dx, Sy);
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, BandX, Sy, BandW, 1, BandW * sizeof (mStripBuf[0]));
  }
  if (S == NULL || *S == 0)
    return;
  UINTN  W = 0;
  for (CONST CHAR16 *p = S; *p != 0; ++p)
    W += FindGlyph (*p)->Adv;
  UINTN  X = (W < mLay.w) ? (mLay.w - W) / 2 : BandX;
  for (; *S != 0; ++S) {
    CONST PICKER_GLYPH  *G = FindGlyph (*S);
    INTN                Gx = (INTN)X + G->Dx, Gy = (INTN)Y + 4 + G->Dy;
    if (G->W > 0 && G->H > 0 && Gx >= 0 && Gy >= 0 &&
        (UINTN)Gx + G->W <= mLay.w && (UINTN)Gy + G->H <= mLay.h)
      BlitGlyphOnBg (Gop, (UINT32)Gx, (UINT32)Gy, G->W, G->H, &gPickerGlyphRle[G->Off], Fg);
    X += G->Adv;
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
  if (Msg != NULL && *Msg != 0) {
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Alert = PIX (0xA4, 0x3D, 0x18);
    DrawBandOnBg (Ui->Gop, mLay.notice_y, Msg, Alert);
  }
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
  if (Ui->Mode != UniXNUUiGraphics || Ui->Gop == NULL || Ui->Portrait ||
      Ui->Width > MN_MAX_W || Ui->Height > MN_MAX_H)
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
    PrecomputeBgLut ();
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
  if (S->w == 0U || S->h == 0U || S->w > MN_SLOT_MAX || S->h > MN_SLOT_MAX)
    return;

  UINTN                          Icon = SlotIcon (Config, Index);
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Ink  = PIX (0x1A, 0x1A, 0x1A);

  /* 1. Restore exact bilinear-interpolated Minimalist Wallpaper background inside slot */
  for (UINT32 dy = 0; dy < S->h; ++dy) {
    for (UINT32 dx = 0; dx < S->w; ++dx)
      mSlotBuf[dy * S->w + dx] = MinimalBgPixel (S->x + dx, S->y + dy);
  }

  /* 2. Composite flat charcoal OS icon + upward triangle OR frosted disc + utility icon */
  if (S->kind == PICKER_SLOT_OS) {
    UINT32  Ix = (S->w > PICKER_OS_ICON_PX) ? (S->w - PICKER_OS_ICON_PX) / 2U : 0U;
    UINT32  Iy = 20U;
    /* Selected OS renders at crisp full #1A1A1A ink; idle OS renders at soft 78% charcoal ink */
    CompositeRle2IntoSlot (S->w, S->h, Ix, Iy, PICKER_OS_ICON_PX, PICKER_OS_ICON_PX,
                           &gPickerIconRle[gPickerOsIconOff[Icon]], Ink, Selected ? 255U : 198U);
    if (Selected) {
      /* Signature rEFInd-minimal crisp upward triangle centered below aligned icon baseline */
      UINT32  BaselineY = Iy + (PICKER_OS_ICON_PX * 86U) / 100U;
      UINT32  Tx        = (S->w > MINIMAL_TRI_BIG_W) ? (S->w - MINIMAL_TRI_BIG_W) / 2U : 0U;
      UINT32  Ty        = BaselineY + 46U;
      CompositeRle2IntoSlot (S->w, S->h, Tx, Ty, MINIMAL_TRI_BIG_W, MINIMAL_TRI_BIG_H,
                             &gPickerIconRle[MINIMAL_TRI_BIG_OFF], Ink, 248U);
    }
  } else {
    if (Selected) {
      UINT32  Rad = (S->w < S->h ? S->w : S->h) * 38U / 100U; /* ~59px radius -> 118px frosted disc */
      CompositeFrostedDisc (S->w, S->h, Rad);
    }
    UINT32  Ix = (S->w > PICKER_UT_ICON_PX) ? (S->w - PICKER_UT_ICON_PX) / 2U : 0U;
    UINT32  Iy = (S->h > PICKER_UT_ICON_PX) ? (S->h - PICKER_UT_ICON_PX) / 2U : 0U;
    CompositeRle2IntoSlot (S->w, S->h, Ix, Iy, PICKER_UT_ICON_PX, PICKER_UT_ICON_PX,
                           &gPickerIconRle[gPickerUtilIconOff[Icon]], Ink, Selected ? 255U : 196U);
  }

  /* 3. Single flicker-free GOP Blt */
  Ui->Gop->Blt (Ui->Gop, mSlotBuf, EfiBltBufferToVideo, 0, 0, S->x, S->y, S->w, S->h,
                S->w * sizeof (mSlotBuf[0]));
}

VOID UniXNUUiPickerDrawFrame (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config)
{
  if (!UniXNUUiPickerIsActive (Ui))
    return;

  /* 1. Render full-screen misty frosted-glass Minimalist Wallpaper in fast 16-row strips */
  UINT32  W = mLay.w;
  UINT32  H = mLay.h;
  for (UINT32 y = 0; y < H; y += MN_STRIP_H) {
    UINT32  Rows = (y + MN_STRIP_H <= H) ? MN_STRIP_H : (H - y);
    for (UINT32 r = 0; r < Rows; ++r) {
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  *Dst = &mStripBuf[r * W];
      UINT32                         Sy   = y + r;
      for (UINT32 x = 0; x < W; ++x)
        Dst[x] = MinimalBgPixel (x, Sy);
    }
    Ui->Gop->Blt (Ui->Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, 0, y, W, Rows, W * sizeof (mStripBuf[0]));
  }

  /* 2. Zero text on normal screen; only draw emergency boot error notice if present */
  DrawBanner (Ui, Config);
}

VOID UniXNUUiPickerDrawStatus (IN UNIXNU_UI *Ui, IN UINTN Line, IN CONST CHAR16 *Text)
{
  if (!UniXNUUiPickerIsActive (Ui) || Line > 2)
    return;
  UINTN  Y[3] = { mLay.status_y, mLay.hint_y, mLay.notice_y };
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  C[3] = { PIX (0x1A, 0x1A, 0x1A), PIX (0x4A, 0x4E, 0x54), PIX (0xA4, 0x3D, 0x18) };
  DrawBandOnBg (Ui->Gop, Y[Line], (Line == 2) ? TrNotice (Text) : Text, C[Line]);
}

VOID UniXNUUiPickerToggleLang (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config, IN UINTN Selected)
{
  (VOID)Ui; (VOID)Config; (VOID)Selected;
  mLang ^= 1U;
}

VOID UniXNUUiPickerDrawCountdown (IN UNIXNU_UI *Ui, IN CONST UNIXNU_CONFIG *Config, IN UINTN TargetIdx,
                                  IN BOOLEAN Terminal, IN BOOLEAN HasInput, IN INTN RemMs)
{
  (VOID)Config; (VOID)TargetIdx; (VOID)HasInput;
  if (!UniXNUUiPickerIsActive (Ui))
    return;
  if (Terminal && RemMs >= 0) {
    CHAR16  Buf[96];
    UINT32  S = (UINT32)((RemMs + 999) / 1000);
    UnicodeSPrint (Buf, sizeof (Buf), L"%s%u%s", gPickerStr[mLang][PICKER_STR_RECOV_PRE],
                   S, gPickerStr[mLang][PICKER_STR_RECOV_SUF]);
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Ink = PIX (0x2A, 0x2E, 0x34);
    DrawBandOnBg (Ui->Gop, mLay.status_y, Buf, Ink);
  }
}

INTN UniXNUUiPickerHitTest (IN UINT32 X, IN UINT32 Y)
{ return mActive ? (INTN)picker_hit_test (&mLay, X, Y) : -1; }

CONST CHAR16 *UniXNUUiPickerCancelStr (VOID)
{ return gPickerStr[mLang][PICKER_STR_CANCEL]; }
