/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Segue-inspired monochrome zero-text graphical boot picker renderer for UniXNU. */
#include "Internal.h"
#include "PickerLogic.h"
#include "BootHandoff.h"
#include "PickerAssets.h"

#define PIX(r, g, b)  { (b), (g), (r), 0 }

enum { C_BG, C_FG, C_IDLE_ICON, C_MUTED, C_AMBER };
STATIC CONST EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mPal[] = {
  PIX (0x00, 0x00, 0x00), /* Pure pitch black canvas (blends seamlessly with bezels) */
  PIX (0xFF, 0xFF, 0xFF), /* Pure crisp white for selected icon & Segue pill bar */
  PIX (0xE0, 0xE0, 0xE0), /* Soft pure white for unselected icon */
  PIX (0x78, 0x7E, 0x8A), /* Quiet muted grey for emergency-only text */
  PIX (0xF5, 0xB9, 0x71), /* Subtle amber ONLY for real boot failure alerts */
};

STATIC struct picker_layout           mLay;
STATIC BOOLEAN                        mActive;
STATIC UINT8                          mLang;
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mBuf[PICKER_OS_ICON_PX * PICKER_OS_ICON_PX];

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

STATIC VOID BlitRle (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN X, UINTN Y, UINTN W, UINTN H,
                     CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg)
{
  UINTN  Total = W * H;
  if (Total == 0 || Total > ARRAY_SIZE (mBuf) || X + W > mLay.w || Y + H > mLay.h)
    return;
  for (UINTN i = 0; i < Total; ) {
    UINT8                          b = *Rle++;
    UINTN                          n = (UINTN)(b >> 2) + 1U;
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  c = Blend2 (Fg, Bg, b & 3U);
    while (n-- > 0 && i < Total)
      mBuf[i++] = c;
  }
  Gop->Blt (Gop, mBuf, EfiBltBufferToVideo, 0, 0, X, Y, W, H, W * sizeof (mBuf[0]));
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

STATIC VOID DrawText (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN X, UINTN Y, UINTN MaxX, CONST CHAR16 *S,
                      EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg)
{
  for (; S != NULL && *S != 0; ++S) {
    CONST PICKER_GLYPH  *G = FindGlyph (*S);
    INTN                Gx = (INTN)X + G->Dx, Gy = (INTN)Y + G->Dy;
    if (G->W > 0 && G->H > 0 && Gx >= 0 && Gy >= 0 &&
        (UINTN)Gx + G->W <= MaxX && (UINTN)Gy + G->H <= mLay.h)
      BlitRle (Gop, (UINTN)Gx, (UINTN)Gy, G->W, G->H, &gPickerGlyphRle[G->Off], Fg, Bg);
    X += G->Adv;
  }
}

STATIC VOID DrawBand (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN Y, CONST CHAR16 *S,
                      EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  FillRect (Gop, 0, Y, mLay.w, PICKER_FONT_HEIGHT + 8, mPal[C_BG]);
  if (S != NULL && *S != 0) {
    UINTN  W = 0;
    for (CONST CHAR16 *p = S; *p != 0; ++p)
      W += FindGlyph (*p)->Adv;
    DrawText (Gop, (W < mLay.w) ? (mLay.w - W) / 2 : 0, Y + 4, mLay.w, S, Fg, mPal[C_BG]);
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
  /* Only draw when an actual boot error/notice exists; stay 100% text-free otherwise. */
  if (Msg != NULL && *Msg != 0)
    DrawBand (Ui->Gop, mLay.notice_y, Msg, mPal[C_AMBER]);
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
  CONST struct picker_slot       *S   = &mLay.slots[Index];
  UINTN                          Icon = SlotIcon (Config, Index);
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Fg   = mPal[Selected ? C_FG : C_IDLE_ICON];

  /* Clear entire slot area to pure black (erases any previous selection pill cleanly) */
  FillRect (Ui->Gop, S->x, S->y, S->w, S->h, mPal[C_BG]);

  if (S->kind == PICKER_SLOT_OS) {
    UINTN  Ix = S->x + (S->w - PICKER_OS_ICON_PX) / 2U;
    UINTN  Iy = S->y + 12U;
    BlitRle (Ui->Gop, Ix, Iy, PICKER_OS_ICON_PX, PICKER_OS_ICON_PX,
             &gPickerIconRle[gPickerOsIconOff[Icon]], Fg, mPal[C_BG]);
    if (Selected) {
      /* Segue signature short rounded white underline centered 62px below aligned icon baseline */
      UINTN  BaselineY = Iy + (PICKER_OS_ICON_PX * 88U) / 100U;
      UINTN  Px        = S->x + (S->w - SEGUE_PILL_BIG_W) / 2U;
      UINTN  Py        = BaselineY + 62U;
      BlitRle (Ui->Gop, Px, Py, SEGUE_PILL_BIG_W, SEGUE_PILL_BIG_H,
               &gPickerIconRle[SEGUE_PILL_BIG_OFF], mPal[C_FG], mPal[C_BG]);
    }
  } else {
    UINTN  Ix = S->x + (S->w - PICKER_UT_ICON_PX) / 2U;
    UINTN  Iy = S->y + (S->h - PICKER_UT_ICON_PX) / 2U - 14U;
    BlitRle (Ui->Gop, Ix, Iy, PICKER_UT_ICON_PX, PICKER_UT_ICON_PX,
             &gPickerIconRle[gPickerUtilIconOff[Icon]], Fg, mPal[C_BG]);
    if (Selected) {
      UINTN  Px = S->x + (S->w - SEGUE_PILL_SM_W) / 2U;
      UINTN  Py = Iy + PICKER_UT_ICON_PX + 24U;
      BlitRle (Ui->Gop, Px, Py, SEGUE_PILL_SM_W, SEGUE_PILL_SM_H,
               &gPickerIconRle[SEGUE_PILL_SM_OFF], mPal[C_FG], mPal[C_BG]);
    }
  }
}

VOID UniXNUUiPickerDrawFrame (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config)
{
  if (!UniXNUUiPickerIsActive (Ui))
    return;
  /* Pure pitch-black zen canvas: zero header, zero borders, zero text */
  FillRect (Ui->Gop, 0, 0, mLay.w, mLay.h, mPal[C_BG]);
  DrawBanner (Ui, Config);
}

VOID UniXNUUiPickerDrawStatus (IN UNIXNU_UI *Ui, IN UINTN Line, IN CONST CHAR16 *Text)
{
  if (!UniXNUUiPickerIsActive (Ui) || Line > 2)
    return;
  /* Normal boot screen never calls DrawStatus; only confirmation dialogs & boot error notices do. */
  UINTN  Y[3] = { mLay.status_y, mLay.hint_y, mLay.notice_y };
  UINT8  C[3] = { C_FG, C_MUTED, C_AMBER };
  DrawBand (Ui->Gop, Y[Line], (Line == 2) ? TrNotice (Text) : Text, mPal[C[Line]]);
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
  /* Keep normal screen 100% text-free; only show emergency recovery countdown if Terminal is active. */
  if (Terminal && RemMs >= 0) {
    CHAR16  Buf[96];
    UINT32  S = (UINT32)((RemMs + 999) / 1000);
    UnicodeSPrint (Buf, sizeof (Buf), L"%s%u%s", gPickerStr[mLang][PICKER_STR_RECOV_PRE],
                   S, gPickerStr[mLang][PICKER_STR_RECOV_SUF]);
    DrawBand (Ui->Gop, mLay.status_y, Buf, mPal[C_MUTED]);
  }
}

INTN UniXNUUiPickerHitTest (IN UINT32 X, IN UINT32 Y)
{ return mActive ? (INTN)picker_hit_test (&mLay, X, Y) : -1; }

CONST CHAR16 *UniXNUUiPickerCancelStr (VOID)
{ return gPickerStr[mLang][PICKER_STR_CANCEL]; }
