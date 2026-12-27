/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Vice City / Synthwave neon graphical boot picker renderer for UniXNU.
 * Supports optional full-color custom 3K wallpaper loaded from \EFI\UniXNU\neon_bg.ebg
 * ("EBG1" 16-byte header + BGR888 pixels, bilinearly upscaled with 4x4 Bayer dithering),
 * falling back seamlessly to the built-in procedural Vice City sunset + Outrun sun + grid. */
#include "Internal.h"
#include "PickerLogic.h"
#include "BootHandoff.h"
#include "PickerAssets.h"

#define PIX(r, g, b)    { (b), (g), (r), 0 }

#define NE_MAX_W        4096U
#define NE_MAX_H        2560U
#define NE_SLOT_MAX     400U
#define NE_STRIP_H      16U

#define NE_BG_MAGIC     0x31474245U /* "EBG1" little-endian */
#define NE_BG_FMT_BGR24 1U
#define NE_BG_MIN_W     320U
#define NE_BG_MIN_H     200U
#define NE_BG_MAX_W     3392U
#define NE_BG_MAX_H     2400U

STATIC struct picker_layout           mLay;
STATIC BOOLEAN                        mActive;
STATIC UINT8                          mLang;
STATIC UINT32                         mHorizonY;
STATIC UINT32                         mSunCx;
STATIC UINT32                         mSunCy;
STATIC UINT32                         mSunR;
STATIC VOID                           *mCustomBgBuf;
STATIC CONST UINT8                    *mCustomBg;
STATIC UINT32                         mCustomBgW;
STATIC UINT32                         mCustomBgH;
STATIC UINT16                         mBgXIdx[NE_MAX_W];
STATIC UINT16                         mBgXFrac[NE_MAX_W];
STATIC UINT16                         mBgYIdx[NE_MAX_H];
STATIC UINT16                         mBgYFrac[NE_MAX_H];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mSkyRow[NE_MAX_H];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mSlotBuf[NE_SLOT_MAX * NE_SLOT_MAX];
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL  mStripBuf[NE_MAX_W * NE_STRIP_H];

STATIC CONST UINT8  mBayer4[4][4] = {
  {  0,  8,  2, 10 },
  { 12,  4, 14,  6 },
  {  3, 11,  1,  9 },
  { 15,  7, 13,  5 },
};

STATIC UINT32 ReadLe32 (CONST UINT8 *P)
{
  return (UINT32)P[0] | ((UINT32)P[1] << 8) | ((UINT32)P[2] << 16) | ((UINT32)P[3] << 24);
}

STATIC UINT8 LerpU8 (UINT8 A, UINT8 B, UINT32 Num, UINT32 Den)
{
  if (Den == 0U) return A;
  if (Num >= Den) return B;
  return (UINT8)((A * (Den - Num) + B * Num + Den / 2U) / Den);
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

STATIC VOID PrecomputeCustomBgLut (VOID)
{
  UINT32  W  = mLay.w;
  UINT32  H  = mLay.h;
  UINT32  Gw = (mCustomBgW > 1U) ? (mCustomBgW - 1U) : 1U;
  UINT32  Gh = (mCustomBgH > 1U) ? (mCustomBgH - 1U) : 1U;

  for (UINT32 x = 0; x < W && x < NE_MAX_W; ++x) {
    UINT32  pos = (W > 1U) ? (UINT32)(((UINT64)x * (UINT64)Gw * 256ULL) / (UINT64)(W - 1U)) : 0U;
    UINT32  idx = pos >> 8;
    UINT32  frc = pos & 255U;
    if (idx >= Gw) {
      idx = Gw - 1U;
      frc = 256U;
    }
    mBgXIdx[x]  = (UINT16)idx;
    mBgXFrac[x] = (UINT16)frc;
  }

  for (UINT32 y = 0; y < H && y < NE_MAX_H; ++y) {
    UINT32  pos = (H > 1U) ? (UINT32)(((UINT64)y * (UINT64)Gh * 256ULL) / (UINT64)(H - 1U)) : 0U;
    UINT32  idx = pos >> 8;
    UINT32  frc = pos & 255U;
    if (idx >= Gh) {
      idx = Gh - 1U;
      frc = 256U;
    }
    mBgYIdx[y]  = (UINT16)idx;
    mBgYFrac[y] = (UINT16)frc;
  }
}

STATIC VOID TryLoadCustomWallpaper (IN CONST UNIXNU_CONFIG *Config)
{
  if (mCustomBgBuf != NULL) {
    FreePool (mCustomBgBuf);
    mCustomBgBuf = NULL;
    mCustomBg    = NULL;
    mCustomBgW   = 0U;
    mCustomBgH   = 0U;
  }

  EFI_HANDLE  Vol = (Config != NULL && Config->Volume != NULL)
                    ? Config->Volume
                    : ErhaiFindPartitionByName ("macos_esp");
  if (Vol == NULL)
    return;

  VOID        *Raw  = NULL;
  UINTN       Size  = 0;
  EFI_STATUS  St    = UniXNUReadFile (Vol, L"\\EFI\\UniXNU\\neon_bg.ebg", &Raw, &Size);
  if (EFI_ERROR (St) || Raw == NULL)
    return;

  if (Size < 16U) {
    FreePool (Raw);
    return;
  }

  CONST UINT8  *Hdr   = (CONST UINT8 *)Raw;
  UINT32       Magic  = ReadLe32 (Hdr + 0U);
  UINT32       BgW    = ReadLe32 (Hdr + 4U);
  UINT32       BgH    = ReadLe32 (Hdr + 8U);
  UINT32       BgFmt  = ReadLe32 (Hdr + 12U);
  UINT64       Expect = 16ULL + (UINT64)BgW * (UINT64)BgH * 3ULL;

  if (Magic != NE_BG_MAGIC || BgFmt != NE_BG_FMT_BGR24 ||
      BgW < NE_BG_MIN_W || BgW > NE_BG_MAX_W ||
      BgH < NE_BG_MIN_H || BgH > NE_BG_MAX_H ||
      (UINT64)Size != Expect) {
    FreePool (Raw);
    return;
  }

  mCustomBgBuf = Raw;
  mCustomBg    = Hdr + 16U;
  mCustomBgW   = BgW;
  mCustomBgH   = BgH;
  PrecomputeCustomBgLut ();
}

STATIC VOID PrecomputeSynthwave (VOID)
{
  /* Vice City sunset sky stops above horizon, deep twilight violet floor below */
  STATIC CONST UINT32  SkyStops[6] = { 0, 200, 440, 700, 880, 1000 };
  STATIC CONST UINT8   SkyRgb[6][3] = {
    { 0x13, 0x07, 0x26 }, /* Midnight indigo top */
    { 0x28, 0x10, 0x4E }, /* Deep royal violet */
    { 0x62, 0x1B, 0x6D }, /* Rich twilight purple */
    { 0xC6, 0x35, 0x7E }, /* Electric sunset magenta */
    { 0xF5, 0x6A, 0x82 }, /* Coral pink horizon glow */
    { 0xFF, 0xAE, 0x6E }, /* Warm Vice City peach horizon */
  };
  STATIC CONST UINT32  FloorStops[3] = { 0, 260, 1000 };
  STATIC CONST UINT8   FloorRgb[3][3] = {
    { 0x26, 0x0D, 0x42 }, /* Reflected horizon violet */
    { 0x14, 0x07, 0x28 }, /* Synthwave grid deep dusk */
    { 0x0C, 0x04, 0x1A }, /* Near-black foreground dusk */
  };

  UINT32  H = mLay.h;
  mHorizonY = (H * 66U) / 100U;
  mSunCx    = mLay.w / 2U;
  mSunR     = (H * 21U) / 100U;
  mSunCy    = (mHorizonY > (mSunR * 35U) / 100U) ? (mHorizonY - (mSunR * 35U) / 100U) : mHorizonY;

  for (UINT32 y = 0; y < H && y < NE_MAX_H; ++y) {
    if (y < mHorizonY) {
      UINT32  Pos = (y * 1000U) / (mHorizonY > 0U ? mHorizonY : 1U);
      mSkyRow[y] = SampleGrad (SkyStops, SkyRgb, 6, Pos);
    } else {
      UINT32  Span = (H > mHorizonY) ? (H - mHorizonY) : 1U;
      UINT32  Pos  = ((y - mHorizonY) * 1000U) / Span;
      mSkyRow[y] = SampleGrad (FloorStops, FloorRgb, 3, Pos);
    }
  }
}

/* Bilinear + 4x4 Bayer-dithered custom wallpaper pixel (24-bit BGR888) */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL CustomBgPixel (UINT32 X, UINT32 Y)
{
  UINT32       x0   = mBgXIdx[X];
  UINT32       fx   = mBgXFrac[X];
  UINT32       ifx  = 256U - fx;
  UINT32       y0   = mBgYIdx[Y];
  UINT32       fy   = mBgYFrac[Y];
  UINT32       ify  = 256U - fy;
  UINTN        row0 = (UINTN)y0 * (UINTN)mCustomBgW;
  UINTN        row1 = (UINTN)(y0 + 1U) * (UINTN)mCustomBgW;
  CONST UINT8  *p00 = &mCustomBg[(row0 + x0) * 3U];
  CONST UINT8  *p10 = &mCustomBg[(row0 + x0 + 1U) * 3U];
  CONST UINT8  *p01 = &mCustomBg[(row1 + x0) * 3U];
  CONST UINT8  *p11 = &mCustomBg[(row1 + x0 + 1U) * 3U];
  UINT32       w00  = ifx * ify;
  UINT32       w10  = fx * ify;
  UINT32       w01  = ifx * fy;
  UINT32       w11  = fx * fy;
  UINT32       dith = (UINT32)mBayer4[Y & 3U][X & 3U] << 12;

  UINT32  b = (p00[0] * w00 + p10[0] * w10 + p01[0] * w01 + p11[0] * w11 + dith) >> 16;
  UINT32  g = (p00[1] * w00 + p10[1] * w10 + p01[1] * w01 + p11[1] * w11 + dith) >> 16;
  UINT32  r = (p00[2] * w00 + p10[2] * w10 + p01[2] * w01 + p11[2] * w11 + dith) >> 16;
  if (b > 255U) b = 255U;
  if (g > 255U) g = 255U;
  if (r > 255U) r = 255U;

  return (EFI_GRAPHICS_OUTPUT_BLT_PIXEL){ (UINT8)b, (UINT8)g, (UINT8)r, 0 };
}

/* Deterministic background pixel: custom 3K wallpaper if present, else procedural Vice City synthwave. */
STATIC EFI_GRAPHICS_OUTPUT_BLT_PIXEL SynthwavePixel (UINT32 X, UINT32 Y)
{
  if (mCustomBg != NULL)
    return CustomBgPixel (X, Y);

  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  C = mSkyRow[Y];

  if (Y < mHorizonY) {
    /* Giant striped Outrun sun + soft radial sunset halo */
    INTN    Dx = (INTN)X - (INTN)mSunCx;
    INTN    Dy = (INTN)Y - (INTN)mSunCy;
    UINT64  D2 = (UINT64)(Dx * Dx) + (UINT64)(Dy * Dy);
    UINT64  R2 = (UINT64)mSunR * (UINT64)mSunR;
    UINT64  HaloR2 = (UINT64)(mSunR * 2U) * (UINT64)(mSunR * 2U);

    if (D2 < HaloR2) {
      if (D2 <= R2) {
        UINT32  RelY = (UINT32)((INTN)Y - ((INTN)mSunCy - (INTN)mSunR));
        UINT32  Dia  = 2U * mSunR;
        UINT32  T100 = (RelY * 1000U) / (Dia > 0U ? Dia : 1U);
        BOOLEAN Cut  = FALSE;
        if (T100 >= 540U && T100 < 562U) Cut = TRUE;
        else if (T100 >= 630U && T100 < 660U) Cut = TRUE;
        else if (T100 >= 725U && T100 < 764U) Cut = TRUE;
        else if (T100 >= 822U && T100 < 872U) Cut = TRUE;
        else if (T100 >= 918U && T100 < 975U) Cut = TRUE;
        if (!Cut) {
          STATIC CONST UINT32  SunStops[3] = { 0, 520, 1000 };
          STATIC CONST UINT8   SunRgb[3][3] = {
            { 0xFF, 0xDF, 0x8A }, /* Warm golden top */
            { 0xFF, 0x62, 0xA8 }, /* Electric hot pink middle */
            { 0xBE, 0x36, 0xC8 }, /* Deep neon magenta bottom */
          };
          C = SampleGrad (SunStops, SunRgb, 3, T100);
        }
      } else {
        UINT32  Ratio = (UINT32)(((HaloR2 - D2) * 84U) / (HaloR2 - R2));
        EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Halo = PIX (0xFF, 0x5C, 0xB0);
        C = BlendAlpha255 (Halo, C, Ratio);
      }
    }
  } else {
    UINT32  Gy = Y - mHorizonY;
    if (Gy < 5U) {
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Glow = PIX (0xFF, 0x7A, 0xC6);
      C = BlendAlpha255 (Glow, C, 235U - Gy * 40U);
    } else {
      UINT32  Depth = Gy + 36U;
      UINT32  FloorH = (mLay.h > mHorizonY) ? (mLay.h - mHorizonY) : 1U;
      UINT32  RowA = (24000U / (Depth > 2U ? Depth - 2U : 1U)) / 28U;
      UINT32  RowB = (24000U / (Depth + 2U)) / 28U;
      BOOLEAN OnH  = (RowA != RowB);
      INTN    DxAbs = ((INTN)X >= (INTN)mSunCx) ? ((INTN)X - (INTN)mSunCx) : ((INTN)mSunCx - (INTN)X);
      UINT32  PerspX = (UINT32)(((UINT64)DxAbs * 420U) / (UINT64)Depth);
      UINT32  XPhase = PerspX % 180U;
      BOOLEAN OnV = (XPhase <= 1U || XPhase >= 179U);

      if (OnH || OnV) {
        UINT32  Fade = 70U + (Gy * 145U) / (FloorH > 0U ? FloorH : 1U);
        if (Fade > 215U) Fade = 215U;
        EFI_GRAPHICS_OUTPUT_BLT_PIXEL  LineC = OnH
          ? (EFI_GRAPHICS_OUTPUT_BLT_PIXEL)PIX (0xFF, 0x5C, 0xB0)
          : (EFI_GRAPHICS_OUTPUT_BLT_PIXEL)PIX (0xAA, 0x6E, 0xFF);
        C = BlendAlpha255 (LineC, C, Fade);
      }
    }
  }

  if ((Y & 3U) == 3U) {
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Dark = PIX (0x08, 0x03, 0x12);
    C = BlendAlpha255 (Dark, C, 24U);
  }
  return C;
}

/* Soft dark twilight circular pillow behind small utility icons when over bright custom wallpaper */
STATIC VOID CompositeDarkGlowIntoSlot (UINT32 SlotW, UINT32 SlotH, UINT32 Radius, UINT32 PeakAlpha)
{
  INTN   Cx = (INTN)(SlotW / 2U);
  INTN   Cy = (INTN)(SlotH / 2U);
  INTN   R2 = (INTN)(Radius * Radius);
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Dark = PIX (0x12, 0x06, 0x22);

  for (UINT32 y = 0; y < SlotH; ++y) {
    INTN  Dy  = (INTN)y - Cy;
    INTN  Dy2 = Dy * Dy;
    for (UINT32 x = 0; x < SlotW; ++x) {
      INTN  Dx = (INTN)x - Cx;
      INTN  D2 = Dx * Dx + Dy2;
      if (D2 < R2) {
        UINT32  T = (UINT32)(R2 - D2);
        UINT32  A = (UINT32)(((UINT64)T * (UINT64)T * (UINT64)PeakAlpha) / ((UINT64)R2 * (UINT64)R2));
        if (A > 0U)
          mSlotBuf[y * SlotW + x] = BlendAlpha255 (Dark, mSlotBuf[y * SlotW + x], A);
      }
    }
  }
}

/* Stream a 2-bit RLE palm silhouette onto the live synthwave background. */
STATIC VOID BlitPalmOnSky (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H, CONST UINT8 *Rle)
{
  if (W == 0U || H == 0U || W > NE_MAX_W || X0 + W > mLay.w || Y0 + H > mLay.h)
    return;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  PalmCol = PIX (0x18, 0x08, 0x2D);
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
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = SynthwavePixel (X0 + x, Sy);
      mStripBuf[x] = (RunA == 0U) ? Bg : BlendAlpha255 (PalmCol, Bg, (UINT32)RunA * 85U);
    }
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, X0, Sy, W, 1, W * sizeof (mStripBuf[0]));
  }
}

/* Stream a 2-byte 256-RGBA RLE sprite (top-left neon sun badge) row-by-row over background. */
STATIC VOID BlitRgba8OnSky (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H, CONST UINT8 *Rle)
{
  if (W == 0U || H == 0U || W > NE_MAX_W || X0 + W > mLay.w || Y0 + H > mLay.h)
    return;
  UINTN  RunLeft = 0;
  UINT8  RunIdx  = 0;

  for (UINT32 y = 0; y < H; ++y) {
    UINT32  Sy = Y0 + y;
    for (UINT32 x = 0; x < W; ++x) {
      if (RunLeft == 0) {
        RunLeft = (UINTN)(*Rle++) + 1U;
        RunIdx  = *Rle++;
      }
      RunLeft--;
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = SynthwavePixel (X0 + x, Sy);
      if (RunIdx == 0U) {
        mStripBuf[x] = Bg;
      } else {
        CONST UINT8                    *P = gNeonPal[RunIdx];
        EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Fg = PIX (P[0], P[1], P[2]);
        mStripBuf[x] = BlendAlpha255 (Fg, Bg, P[3]);
      }
    }
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, X0, Sy, W, 1, W * sizeof (mStripBuf[0]));
  }
}

/* Composite a 2-byte 256-RGBA RLE sprite into mSlotBuf with full alpha neon bloom! */
STATIC VOID CompositeRgba8IntoSlot (
  UINT32 SlotW, UINT32 SlotH, UINT32 OffX, UINT32 OffY, UINT32 Iw, UINT32 Ih, CONST UINT8 *Rle)
{
  UINTN  Total = (UINTN)Iw * (UINTN)Ih;
  UINTN  i     = 0;
  while (i < Total) {
    UINTN  n   = (UINTN)(*Rle++) + 1U;
    UINT8  idx = *Rle++;
    if (idx == 0U) {
      i += n;
      continue;
    }
    CONST UINT8                    *P = gNeonPal[idx];
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Fg = PIX (P[0], P[1], P[2]);
    UINT32                         A  = P[3];
    while (n-- > 0 && i < Total) {
      UINT32  lx = OffX + (UINT32)(i % Iw);
      UINT32  ly = OffY + (UINT32)(i / Iw);
      if (lx < SlotW && ly < SlotH)
        mSlotBuf[ly * SlotW + lx] = BlendAlpha255 (Fg, mSlotBuf[ly * SlotW + lx], A);
      i++;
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

STATIC VOID BlitGlyphOnSky (
  EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINT32 X0, UINT32 Y0, UINT32 W, UINT32 H,
  CONST UINT8 *Rle, EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  if (W == 0U || H == 0U || W > NE_MAX_W || X0 + W > mLay.w || Y0 + H > mLay.h)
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
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = SynthwavePixel (X0 + x, Sy);
      mStripBuf[x] = (RunA == 0U) ? Bg : BlendAlpha255 (Fg, Bg, (UINT32)RunA * 85U);
    }
    Gop->Blt (Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, X0, Sy, W, 1, W * sizeof (mStripBuf[0]));
  }
}

STATIC VOID DrawBandOnSky (EFI_GRAPHICS_OUTPUT_PROTOCOL *Gop, UINTN Y, CONST CHAR16 *S,
                           EFI_GRAPHICS_OUTPUT_BLT_PIXEL Fg)
{
  UINT32  BandH = PICKER_FONT_HEIGHT + 8U;
  UINT32  BandX = (mLay.w > 2200U) ? (mLay.w - 2200U) / 2U : 0U;
  UINT32  BandW = mLay.w - 2U * BandX;
  if (Y + BandH > mLay.h || BandW > NE_MAX_W)
    return;
  for (UINT32 dy = 0; dy < BandH; ++dy) {
    UINT32  Sy = (UINT32)Y + dy;
    for (UINT32 dx = 0; dx < BandW; ++dx) {
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Bg = SynthwavePixel (BandX + dx, Sy);
      if (mCustomBg != NULL && S != NULL && *S != 0) {
        EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Tint = PIX (0x12, 0x06, 0x22);
        Bg = BlendAlpha255 (Tint, Bg, 128U);
      }
      mStripBuf[dx] = Bg;
    }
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
      BlitGlyphOnSky (Gop, (UINT32)Gx, (UINT32)Gy, G->W, G->H, &gPickerGlyphRle[G->Off], Fg);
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
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Peach = PIX (0xFF, 0xC4, 0x78);
    DrawBandOnSky (Ui->Gop, mLay.notice_y, Msg, Peach);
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
      Ui->Width > NE_MAX_W || Ui->Height > NE_MAX_H)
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
    PrecomputeSynthwave ();
    TryLoadCustomWallpaper (Config);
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
  if (S->w == 0U || S->h == 0U || S->w > NE_SLOT_MAX || S->h > NE_SLOT_MAX)
    return;

  UINTN  Icon = SlotIcon (Config, Index);

  /* 1. Restore exact background pixel (custom 3K wallpaper OR procedural synthwave) inside slot */
  for (UINT32 dy = 0; dy < S->h; ++dy) {
    for (UINT32 dx = 0; dx < S->w; ++dx)
      mSlotBuf[dy * S->w + dx] = SynthwavePixel (S->x + dx, S->y + dy);
  }

  /* 1b. Soft ambient dusk pillow behind icons when floating over bright custom photography */
  if (mCustomBg != NULL) {
    UINT32  Rad = (S->w < S->h ? S->w : S->h) / 2U;
    CompositeDarkGlowIntoSlot (S->w, S->h, Rad, (S->kind == PICKER_SLOT_OS) ? (Selected ? 112U : 84U) : (Selected ? 148U : 118U));
  }

  /* 2. Composite glowing double-tube pink-to-violet neon selection frame when selected */
  if (Selected) {
    if (S->kind == PICKER_SLOT_OS && S->w >= NEON_SEL_BIG_PX && S->h >= NEON_SEL_BIG_PX) {
      CompositeRgba8IntoSlot (S->w, S->h, (S->w - NEON_SEL_BIG_PX) / 2U, (S->h - NEON_SEL_BIG_PX) / 2U,
                              NEON_SEL_BIG_PX, NEON_SEL_BIG_PX, &gPickerIconRle[NEON_SEL_BIG_OFF]);
    } else if (S->kind == PICKER_SLOT_UTIL && S->w >= NEON_SEL_SM_PX && S->h >= NEON_SEL_SM_PX) {
      CompositeRgba8IntoSlot (S->w, S->h, (S->w - NEON_SEL_SM_PX) / 2U, (S->h - NEON_SEL_SM_PX) / 2U,
                              NEON_SEL_SM_PX, NEON_SEL_SM_PX, &gPickerIconRle[NEON_SEL_SM_OFF]);
    }
  }

  /* 3. Composite full-color Vice City sunset + palm + neon-rim OS/tool icon */
  if (S->kind == PICKER_SLOT_OS) {
    UINT32  Ox = (S->w > PICKER_OS_ICON_PX) ? (S->w - PICKER_OS_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_OS_ICON_PX) ? (S->h - PICKER_OS_ICON_PX) / 2U : 0U;
    CompositeRgba8IntoSlot (S->w, S->h, Ox, Oy, PICKER_OS_ICON_PX, PICKER_OS_ICON_PX,
                            &gPickerIconRle[gPickerOsIconOff[Icon]]);
  } else {
    UINT32  Ox = (S->w > PICKER_UT_ICON_PX) ? (S->w - PICKER_UT_ICON_PX) / 2U : 0U;
    UINT32  Oy = (S->h > PICKER_UT_ICON_PX) ? (S->h - PICKER_UT_ICON_PX) / 2U : 0U;
    CompositeRgba8IntoSlot (S->w, S->h, Ox, Oy, PICKER_UT_ICON_PX, PICKER_UT_ICON_PX,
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

  /* 1. Render full-screen background (custom 3K wallpaper OR Vice City synthwave) in 16-row strips */
  UINT32  W = mLay.w;
  UINT32  H = mLay.h;
  for (UINT32 y = 0; y < H; y += NE_STRIP_H) {
    UINT32  Rows = (y + NE_STRIP_H <= H) ? NE_STRIP_H : (H - y);
    for (UINT32 r = 0; r < Rows; ++r) {
      EFI_GRAPHICS_OUTPUT_BLT_PIXEL  *Dst = &mStripBuf[r * W];
      UINT32                         Sy   = y + r;
      for (UINT32 x = 0; x < W; ++x)
        Dst[x] = SynthwavePixel (x, Sy);
    }
    Ui->Gop->Blt (Ui->Gop, mStripBuf, EfiBltBufferToVideo, 0, 0, 0, y, W, Rows, W * sizeof (mStripBuf[0]));
  }

  /* 2. Framing left & right tropical palm tree silhouettes ONLY in procedural fallback mode */
  if (mCustomBg == NULL && W >= 2U * NEON_PALM_W + 900U && H >= NEON_PALM_H + 100U) {
    UINT32  Py = H - NEON_PALM_H;
    BlitPalmOnSky (Ui->Gop, 0U, Py, NEON_PALM_W, NEON_PALM_H, &gNeonPalmRle[0]);
    BlitPalmOnSky (Ui->Gop, W - NEON_PALM_W, Py, NEON_PALM_W, NEON_PALM_H, &gNeonPalmRle[NEON_PALM_R_OFF]);
  }

  /* 3. Top-left glowing striped sunset sun + Audiowide "neon" badge */
  if (W >= NEON_BADGE_W + 200U && H >= NEON_BADGE_H + 200U) {
    BlitRgba8OnSky (Ui->Gop, 96U, 80U, NEON_BADGE_W, NEON_BADGE_H, &gPickerIconRle[NEON_BADGE_OFF]);
  }

  /* 4. Emergency boot error notice only if one occurred */
  DrawBanner (Ui, Config);
}

VOID UniXNUUiPickerDrawStatus (IN UNIXNU_UI *Ui, IN UINTN Line, IN CONST CHAR16 *Text)
{
  if (!UniXNUUiPickerIsActive (Ui) || Line > 2)
    return;
  UINTN  Y[3] = { mLay.status_y, mLay.hint_y, mLay.notice_y };
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  C[3] = { PIX (0xFF, 0xF0, 0xFA), PIX (0xAA, 0x6E, 0xFF), PIX (0xFF, 0xC4, 0x78) };
  DrawBandOnSky (Ui->Gop, Y[Line], (Line == 2) ? TrNotice (Text) : Text, C[Line]);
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
    EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Core = PIX (0xFF, 0xF0, 0xFA);
    DrawBandOnSky (Ui->Gop, mLay.status_y, Buf, Core);
  }
}

INTN UniXNUUiPickerHitTest (IN UINT32 X, IN UINT32 Y)
{ return mActive ? (INTN)picker_hit_test (&mLay, X, Y) : -1; }

CONST CHAR16 *UniXNUUiPickerCancelStr (VOID)
{ return gPickerStr[mLang][PICKER_STR_CANCEL]; }
