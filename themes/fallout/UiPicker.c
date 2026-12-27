/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Fallout RobCo CRT terminal graphical boot picker renderer for UniXNU. */
#include "Internal.h"
#include "PickerLogic.h"
#include "BootHandoff.h"
#include "PickerAssets.h"

#define PIX(r, g, b)  { (b), (g), (r), 0 }

#define FO_MAX_W      4096U
#define FO_MAX_H      2560U
#define FO_SLOT_MAX   440U
#define FO_STRIP_H    16U

enum { C_BEZEL, C_PHOS_BRIGHT, C_PHOS_IDLE, C_HEADER, C_MASCOT, C_AMBER };
STATIC CONST EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mPal[] = {
  PIX (0x03, 0x06, 0x03), /* Outer CRT bezel */
  PIX (0x83, 0xF7, 0x95), /* Bright Fallout phosphor green (#83F795) for selected icon & frame */
  PIX (0x66, 0xD8, 0x7A), /* Unselected phosphor green icon */
  PIX (0x70, 0xDE, 0x85), /* RobCo header phosphor green */
  PIX (0x67, 0xD9, 0x7A), /* Vault Boy phosphor green */
  PIX (0xF5, 0xC8, 0x62), /* Pip-Boy amber for emergency error alerts */
};

STATIC struct picker_layout           mLay;
STATIC BOOLEAN                        mActive;
STATIC UINT8                          mLang;
STATIC UINT32                         mBorder;
STATIC UINT32                         mRadius;
STATIC UINT32                         mScanPitch;
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mRowBase[FO_MAX_H];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mRowRim[FO_MAX_H];
STATIC UINT8                          mRowScanMod[FO_MAX_H]; /* 0..255 scanline overlay brightness on art */
STATIC UINT8                          mColShade[FO_MAX_W];   /* 0..255 left/right CRT edge darkening */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mSlotBuf[FO_SLOT_MAX * FO_SLOT_MAX];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mStripBuf[FO_MAX_W * FO_STRIP_H];

STATIC UINT8 LerpU8 (UINT8 A, UINT8 B, UINT32 Num, UINT32 Den)
{
  if (Den == 0U)
    return A;
  if (Num >= Den)
    return B;
  return (UINT8)((A * (Den - Num) + B * Num + Den / 2U) / Den);
}

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL BlendAlpha255 (
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Bg, UINT32 A)
{
  if (A == 0U)
    return Bg;
  if (A >= 255U)
    return Fg;
  UINT32  Inv = 255U - A;
  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){
    (UINT8)((Fg.Blue * A + Bg.Blue * Inv + 127U) / 255U),
    (UINT8)((Fg.Green * A + Bg.Green * Inv + 127U) / 255U),
    (UINT8)((Fg.Red * A + Bg.Red * Inv + 127U) / 255U),
    0
  };
}

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL SampleGrad (
  CONST UINT32 *Stops, CONST UINT8 (*Rgb)[3], UINTN Count, UINT32 Pos1000)
{
  if (Pos1000 <= Stops[0])
    return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL)PIX (Rgb[0][0], Rgb[0][1], Rgb[0][2]);
  for (UINTN i = 1; i < Count; ++i) {
    if (Pos1000 <= Stops[i]) {
      UINT32  Span = Stops[i] - Stops[i - 1];
      UINT32  Rel  = Pos1000 - Stops[i - 1];
      return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL)PIX (
        LerpU8 (Rgb[i - 1][0], Rgb[i][0], Rel, Span),
        LerpU8 (Rgb[i - 1][1], Rgb[i][1], Rel, Span),
        LerpU8 (Rgb[i - 1][2], Rgb[i][2], Rel, Span));
    }
  }
  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL)PIX (Rgb[Count - 1][0], Rgb[Count - 1][1], Rgb[Count - 1][2]);
}

STATIC VOID PrecomputeCrtTables (VOID)
{
  /* Exact phosphor gradient stops from AlexFyod/fallout-refind-theme generate-backgrounds.py */
  STATIC CONST UINT32  PhosStops[6] = { 0, 130, 300, 620, 930, 1000 };
  STATIC CONST UINT8   PhosRgb[6][3] = {
    { 0x20, 0x44, 0x2A }, { 0x11, 0x32, 0x1B }, { 0x07, 0x1C, 0x0C },
    { 0x07, 0x1A, 0x0B }, { 0x0B, 0x22, 0x10 }, { 0x11, 0x32, 0x18 },
  };
  STATIC CONST UINT32  RimStops[4] = { 0, 120, 540, 1000 };
  STATIC CONST UINT8   RimRgb[4][3] = {
    { 0x43, 0x78, 0x54 }, { 0x25, 0x4D, 0x30 }, { 0x10, 0x27, 0x18 }, { 0x23, 0x44, 0x2A },
  };
  /* Exact scanline wave stops (color + opacity 0..255) */
  STATIC CONST UINT32  ScanStops[6] = { 0, 220, 460, 580, 820, 1000 };
  STATIC CONST UINT8   ScanRgb[6][3] = {
    { 0x09, 0x1B, 0x0D }, { 0x17, 0x3B, 0x20 }, { 0x4D, 0x9B, 0x5A },
    { 0x4D, 0x9B, 0x5A }, { 0x17, 0x3B, 0x20 }, { 0x09, 0x1B, 0x0D },
  };
  STATIC CONST UINT8   ScanAlpha[6] = { 179, 97, 59, 59, 112, 179 };

  UINT32  W = mLay.w;
  UINT32  H = mLay.h;
  mBorder    = (H * 17U) / 1000U;
  if (mBorder < 12U) mBorder = 12U;
  mRadius    = (H * 57U) / 1000U;
  mScanPitch = (H * 8U) / 1000U;
  if (mScanPitch < 5U)  mScanPitch = 5U;
  if (mScanPitch > 16U) mScanPitch = 16U;

  UINT32  ScrH = (H > 2U * mBorder) ? (H - 2U * mBorder) : 1U;
  for (UINT32 y = 0; y < H && y < FO_MAX_H; ++y) {
    UINT32  YRel = (y > mBorder) ? (y - mBorder) : 0U;
    UINT32  Pos  = (YRel * 1000U) / ScrH;
    if (Pos > 1000U) Pos = 1000U;
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Base = SampleGrad (PhosStops, PhosRgb, 6, Pos);
    mRowRim[y] = SampleGrad (RimStops, RimRgb, 4, Pos);

    UINT32  SPos = ((y % mScanPitch) * 1000U) / mScanPitch;
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  ScanC = SampleGrad (ScanStops, ScanRgb, 6, SPos);
    UINT32  SA = ScanAlpha[0];
    for (UINTN i = 1; i < 6; ++i) {
      if (SPos <= ScanStops[i]) {
        SA = LerpU8 (ScanAlpha[i - 1], ScanAlpha[i], SPos - ScanStops[i - 1], ScanStops[i] - ScanStops[i - 1]);
        break;
      }
    }
    mRowBase[y]    = BlendAlpha255 (ScanC, Base, SA);
    /* Subtle 18% scanline trough modulation on lit artwork so icons sit inside CRT glass */
    mRowScanMod[y] = (UINT8)(212U + ((255U - SA) * 43U) / 255U);
  }

  UINT32  ScrW  = (W > 2U * mBorder) ? (W - 2U * mBorder) : 1U;
  UINT32  EdgeW = (ScrW * 13U) / 100U;
  if (EdgeW < 1U) EdgeW = 1U;
  for (UINT32 x = 0; x < W && x < FO_MAX_W; ++x) {
    UINT32  D = 0;
    if (x < mBorder)
      D = 0;
    else if (x >= W - mBorder)
      D = 0;
    else {
      UINT32  Dl = x - mBorder;
      UINT32  Dr = (W - mBorder - 1U) - x;
      D = (Dl < Dr) ? Dl : Dr;
    }
    if (D < EdgeW)
      mColShade[x] = (UINT8)((97U * (EdgeW - D)) / EdgeW); /* 0.38 * 255 = 97 */
    else
      mColShade[x] = 0U;
  }
}

/* Return exact CRT pixel at (X, Y): rounded bezel, glowing rim, phosphor gradient, vignette & scanlines. */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL CrtPixel (UINT32 X, UINT32 Y)
{
  UINT32  B = mBorder;
  UINT32  W = mLay.w;
  UINT32  H = mLay.h;
  UINT32  R = mRadius;

  if (X < B || X >= W - B || Y < B || Y >= H - B)
    return mPal[C_BEZEL];

  /* Check rounded corners of CRT glass */
  UINT32  Ix = X - B;
  UINT32  Iy = Y - B;
  UINT32  Sw = W - 2U * B;
  UINT32  Sh = H - 2U * B;
  UINT32  Rim = (H >= 1800U) ? 3U : 2U;

  BOOLEAN InCorner = FALSE;
  UINT32  Dx = 0, Dy = 0;
  if (Ix < R && Iy < R) {
    InCorner = TRUE; Dx = R - Ix; Dy = R - Iy;
  } else if (Ix >= Sw - R && Iy < R) {
    InCorner = TRUE; Dx = Ix - (Sw - R - 1U); Dy = R - Iy;
  } else if (Ix < R && Iy >= Sh - R) {
    InCorner = TRUE; Dx = R - Ix; Dy = Iy - (Sh - R - 1U);
  } else if (Ix >= Sw - R && Iy >= Sh - R) {
    InCorner = TRUE; Dx = Ix - (Sw - R - 1U); Dy = Iy - (Sh - R - 1U);
  }

  if (InCorner) {
    UINT32  D2   = Dx * Dx + Dy * Dy;
    UINT32  Rout = R * R;
    UINT32  Rin  = (R > Rim) ? (R - Rim) * (R - Rim) : 0U;
    if (D2 > Rout)
      return mPal[C_BEZEL];
    if (D2 >= Rin)
      return mRowRim[Y];
  } else if (Ix < Rim || Ix >= Sw - Rim || Iy < Rim || Iy >= Sh - Rim) {
    return mRowRim[Y];
  }

  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  C = mRowBase[Y];
  UINT8                          ShA = mColShade[X];
  if (ShA > 0U) {
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Dark = PIX (0x00, 0x0A, 0x03);
    C = BlendAlpha255 (Dark, C, ShA);
  }
  return C;
}

STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL ModulateScan (EFI_GRAPHICS_OUTPUT_BLT_PIXEL C, UINT32 Y)
{
  UINT32  M = mRowScanMod[Y];
  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){
    (UINT8)((C.Blue * M) / 255U),
    (UINT8)((C.Green * M) / 255U),
    (UINT8)((C.Red * M) / 255U),
    0
  };
}

/* Stream large 2-bit RLE artwork (RobCo header or Vault Boy) row-by-row over the CRT background. */
STATIC VOID BlitRleOnCrt (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H,
  CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  if (W == 0U || H == 0U || W > FO_MAX_W || X0 + W > mLay.w || Y0 + H > mLay.h)
    return;
  UINTN  RunLeft = 0;
  UINT8  RunA    = 0;

  for (UINT32 y = 0; y < H; ++y) {
    UINT32                         Sy  = Y0 + y;
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  MFg = ModulateScan (Fg, Sy);
    for (UINT32 x = 0; x < W; ++x) {
      if (RunLeft == 0) {
        UINT8  b = *Rle++;
        RunLeft = (UINTN)(b >> 2) + 1U;
        RunA    = b & 3U;
      }
      RunLeft--;
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = CrtPixel (X0 + x, Sy);
      if (RunA == 0U)
        mStripBuf[x] = Bg;
      else
        mStripBuf[x] = BlendAlpha255 (MFg, Bg, (UINT32)RunA * 85U);
    }
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, X0, Sy, W, 1, W * sizeof (mStripBuf[0]));
  }
}

/* Draw glowing Fallout selection frame (translucent phosphor fill + thin border + bold corner brackets) into mSlotBuf. */
STATIC VOID OverlayFalloutSelection (UINT32 SlotW, UINT32 SlotH, BOOLEAN IsBig)
{
  UINT32  R    = IsBig ? 26U : 16U;
  UINT32  Arm  = IsBig ? 94U : 40U;
  UINT32  Thin = IsBig ? 4U  : 3U;
  UINT32  Bold = IsBig ? 9U  : 6U;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Glow = mPal[C_PHOS_BRIGHT];

  for (UINT32 y = 0; y < SlotH; ++y) {
    for (UINT32 x = 0; x < SlotW; ++x) {
      /* Distance inside rounded rect */
      UINT32  Dx = 0, Dy = 0;
      BOOLEAN Corner = FALSE;
      if (x < R && y < R) { Corner = TRUE; Dx = R - x; Dy = R - y; }
      else if (x >= SlotW - R && y < R) { Corner = TRUE; Dx = x - (SlotW - R - 1U); Dy = R - y; }
      else if (x < R && y >= SlotH - R) { Corner = TRUE; Dx = R - x; Dy = y - (SlotH - R - 1U); }
      else if (x >= SlotW - R && y >= SlotH - R) { Corner = TRUE; Dx = x - (SlotW - R - 1U); Dy = y - (SlotH - R - 1U); }

      UINT32  Alpha = 0U;
      if (Corner) {
        UINT32  D2 = Dx * Dx + Dy * Dy;
        if (D2 > R * R)
          continue;
        UINT32  RinB = (R > Bold) ? (R - Bold) * (R - Bold) : 0U;
        if (D2 >= RinB)
          Alpha = 220U; /* Glowing thick rounded corner arc */
        else
          Alpha = 42U;  /* Translucent phosphor glow interior */
      } else {
        BOOLEAN NearH = (y < Bold) || (y >= SlotH - Bold);
        BOOLEAN NearV = (x < Bold) || (x >= SlotW - Bold);
        BOOLEAN ThinH = (y < Thin) || (y >= SlotH - Thin);
        BOOLEAN ThinV = (x < Thin) || (x >= SlotW - Thin);
        BOOLEAN InArmX = (x < Arm) || (x >= SlotW - Arm);
        BOOLEAN InArmY = (y < Arm) || (y >= SlotH - Arm);
        if ((NearH && InArmX) || (NearV && InArmY))
          Alpha = 220U; /* Bold Fallout corner brackets */
        else if (ThinH || ThinV)
          Alpha = 110U; /* Subtle phosphor connecting edge */
        else
          Alpha = 42U;  /* Translucent green CRT glow interior */
      }
      mSlotBuf[y * SlotW + x] = BlendAlpha255 (Glow, mSlotBuf[y * SlotW + x], Alpha);
    }
  }
}

STATIC VOID CompositeRleIntoSlot (
  UINT32 SlotX, UINT32 SlotY, UINT32 SlotW, UINT32 SlotH,
  UINT32 OffX, UINT32 OffY, UINT32 Iw, UINT32 Ih,
  CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  (VOID)SlotX;
  UINTN  Total = (UINTN)Iw * (UINTN)Ih;
  UINTN  i     = 0;
  while (i < Total) {
    UINT8  b = *Rle++;
    UINTN  n = (UINTN)(b >> 2) + 1U;
    UINT8  a = b & 3U;
    while (n-- > 0 && i < Total) {
      if (a > 0U) {
        UINT32  lx = OffX + (UINT32)(i % Iw);
        UINT32  ly = OffY + (UINT32)(i / Iw);
        if (lx < SlotW && ly < SlotH) {
          EFI_GRAPHICS_OUTPUT_BLT_PIXEL  MFg = ModulateScan (Fg, SlotY + ly);
          mSlotBuf[ly * SlotW + lx] = BlendAlpha255 (MFg, mSlotBuf[ly * SlotW + lx], (UINT32)a * 85U);
        }
      }
      i++;
    }
  }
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

/* Render text seamlessly over CRT background (only used for confirmation dialogs or emergency notices). */
STATIC VOID DrawBandOnCrt (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN Y, CONST CHAR16 *S,
                           EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  UINT32  BandH = PICKER_FONT_HEIGHT + 8U;
  UINT32  BandX = mBorder + 60U;
  UINT32  BandW = (mLay.w > 2U * BandX) ? (mLay.w - 2U * BandX) : mLay.w;
  if (Y + BandH > mLay.h || BandW > FO_MAX_W)
    return;

  /* Restore clean CRT scanlines across band first */
  for (UINT32 dy = 0; dy < BandH; ++dy) {
    UINT32  Sy = (UINT32)Y + dy;
    for (UINT32 dx = 0; dx < BandW; ++dx)
      mStripBuf[dx] = CrtPixel (BandX + dx, Sy);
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
    INTN                Gx = (INTN)X + G->Dx;
    INTN                Gy = (INTN)Y + 4 + G->Dy;
    if (G->W > 0 && G->H > 0 && Gx >= 0 && Gy >= 0 &&
        (UINTN)Gx + G->W <= mLay.w && (UINTN)Gy + G->H <= mLay.h)
      BlitRleOnCrt (Gop, (UINT32)Gx, (UINT32)Gy, G->W, G->H, &gPickerGlyphRle[G->Off], Fg);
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
  if (Msg != NULL && *Msg != 0)
    DrawBandOnCrt (Ui->Gop, mLay.notice_y, Msg, mPal[C_AMBER]);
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
      Ui->Width > FO_MAX_W || Ui->Height > FO_MAX_H)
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
    PrecomputeCrtTables ();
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
  if (S->w == 0U || S->h == 0U || S->w > FO_SLOT_MAX || S->h > FO_SLOT_MAX)
    return;

  UINTN                          Icon = SlotIcon (Config, Index);
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Fg   = mPal[Selected ? C_PHOS_BRIGHT : C_PHOS_IDLE];

  /* 1. Restore exact CRT phosphor + scanline background inside the slot */
  for (UINT32 dy = 0; dy < S->h; ++dy) {
    for (UINT32 dx = 0; dx < S->w; ++dx)
      mSlotBuf[dy * S->w + dx] = CrtPixel (S->x + dx, S->y + dy);
  }

  /* 2. Draw glowing Fallout rounded corner-bracket reticle when selected */
  if (Selected)
    OverlayFalloutSelection (S->w, S->h, S->kind == PICKER_SLOT_OS);

  /* 3. Composite authentic Fallout phosphor icon */
  if (S->kind == PICKER_SLOT_OS) {
    UINT32  Ox = (S->w > PICKER_OS_ICON_PX) ? (S->w - PICKER_OS_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_OS_ICON_PX) ? (S->h - PICKER_OS_ICON_PX) / 2U : 0U;
    CompositeRleIntoSlot (S->x, S->y, S->w, S->h, Ox, Oy, PICKER_OS_ICON_PX, PICKER_OS_ICON_PX,
                          &gPickerIconRle[gPickerOsIconOff[Icon]], Fg);
  } else {
    UINT32  Ox = (S->w > PICKER_UT_ICON_PX) ? (S->w - PICKER_UT_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_UT_ICON_PX) ? (S->h - PICKER_UT_ICON_PX) / 2U : 0U;
    CompositeRleIntoSlot (S->x, S->y, S->w, S->h, Ox, Oy, PICKER_UT_ICON_PX, PICKER_UT_ICON_PX,
                          &gPickerIconRle[gPickerUtilIconOff[Icon]], Fg);
  }

  /* 4. Single flicker-free GOP Blt */
  Ui->Gop->Blt (Ui->Gop, mSlotBuf, EfiBltBufferToVideo, 0, 0, S->x, S->y, S->w, S->h,
                S->w * sizeof (mSlotBuf[0]));
}

VOID UniXNUUiPickerDrawFrame (IN UNIXNU_UI *Ui, IN UNIXNU_CONFIG *Config)
{
  if (!UniXNUUiPickerIsActive (Ui))
    return;

  /* 1. Render full-screen RobCo CRT bezel, phosphor gradient, vignette & scanlines in 16-row strips */
  UINT32  W = mLay.w;
  UINT32  H = mLay.h;
  for (UINT32 y = 0; y < H; y += FO_STRIP_H) {
    UINT32  Rows = (y + FO_STRIP_H <= H) ? FO_STRIP_H : (H - y);
    for (UINT32 r = 0; r < Rows; ++r) {
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  *Dst = &mStripBuf[r * W];
      UINT32                         Sy   = y + r;
      for (UINT32 x = 0; x < W; ++x)
        Dst[x] = CrtPixel (x, Sy);
    }
    Ui->Gop->Blt (Ui->Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, 0, y, W, Rows, W * sizeof (mStripBuf[0]));
  }

  /* 2. Composite authentic RobCo Industries top header */
  if (W >= FALLOUT_HEADER_W + 2U * mBorder && H >= FALLOUT_HEADER_H + 200U) {
    UINT32  Hx = (W - FALLOUT_HEADER_W) / 2U;
    UINT32  Hy = (H * 42U) / 1000U;
    BlitRleOnCrt (Ui->Gop, Hx, Hy, FALLOUT_HEADER_W, FALLOUT_HEADER_H,
                  &gPickerIconRle[FALLOUT_HEADER_OFF], mPal[C_HEADER]);
  }

  /* 3. Composite authentic winking thumbs-up Vault Boy mascot in bottom-right corner */
  if (W >= FALLOUT_MASCOT_W + 2U * mBorder + 80U && H >= FALLOUT_MASCOT_H + 2U * mBorder + 80U) {
    UINT32  Mx = W - FALLOUT_MASCOT_W - mBorder - (H * 29U) / 1000U;
    UINT32  My = H - FALLOUT_MASCOT_H - mBorder - (H * 22U) / 1000U;
    BlitRleOnCrt (Ui->Gop, Mx, My, FALLOUT_MASCOT_W, FALLOUT_MASCOT_H,
                  &gPickerIconRle[FALLOUT_MASCOT_OFF], mPal[C_MASCOT]);
  }

  /* 4. Emergency boot error notice only if one occurred */
  DrawBanner (Ui, Config);
}

VOID UniXNUUiPickerDrawStatus (IN UNIXNU_UI *Ui, IN UINTN Line, IN CONST CHAR16 *Text)
{
  if (!UniXNUUiPickerIsActive (Ui) || Line > 2)
    return;
  UINTN  Y[3] = { mLay.status_y, mLay.hint_y, mLay.notice_y };
  UINT8  C[3] = { C_PHOS_BRIGHT, C_PHOS_IDLE, C_AMBER };
  DrawBandOnCrt (Ui->Gop, Y[Line], (Line == 2) ? TrNotice (Text) : Text, mPal[C[Line]]);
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
    DrawBandOnCrt (Ui->Gop, mLay.status_y, Buf, mPal[C_PHOS_IDLE]);
  }
}

INTN UniXNUUiPickerHitTest (IN UINT32 X, IN UINT32 Y)
{ return mActive ? (INTN)picker_hit_test (&mLay, X, Y) : -1; }

CONST CHAR16 *UniXNUUiPickerCancelStr (VOID)
{ return gPickerStr[mLang][PICKER_STR_CANCEL]; }
