#!/usr/bin/env python3
"""Generate rEFInd-calm themed PickerAssets.h from upstream PickerAssets.h + fatelessdev/rEFInd-calm assets.

Visual fidelity to fatelessdev/rEFInd-calm:
  - 128x90 RGB control grid sampled from original alpine-twilight background.png (with baked-in
    "rEFInd" sky text seamlessly interpolated out so the screen stays 100% clean & text-free),
    bilinear-upscaled + 4x4 Bayer-dithered at native 3392x2400 in C (mean error 0.44/255, ~34.5 KB).
  - Bold solid pure-white OS icons (300x300): iconic Apple silhouette + authentic rEFInd-calm
    Android bugdroid upper-body silhouette (and authentic Ubuntu / Unknown icons).
  - Authentic rEFInd-calm utility icons (84x84): bold circular dual-arrow Reset, bold Power Shutdown,
    matching bold solid Lightning Fastboot, and authentic 8-pin IC Chip (func_firmware) Install & Update.
  - Authentic rEFInd-calm selection indicators: crisp white horizontal bar (selection_big -> 112x8)
    under OS icons, crisp white upward triangle (selection_small -> 34x16) under utility icons.
"""
import argparse
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

OS_ICON_PX = 300
UT_ICON_PX = 84
BAR_BIG_W, BAR_BIG_H = 112, 8
TRI_SM_W, TRI_SM_H = 34, 16
BG_GRID_W, BG_GRID_H = 128, 90


def cubic_bezier(p0, p1, p2, p3, steps=48):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def render_apple_icon(size: int = OS_ICON_PX) -> Image.Image:
    """Crisp solid white Apple silhouette baseline-aligned to rEFInd-calm's os_android.png."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    scale = S * 0.72 / 1000.0
    ox = (S - 814.0 * scale) / 2.0
    oy = S * 0.85 - 1000.0 * scale
    pt = lambda x, y: (ox + x * scale, oy + y * scale)

    body = []
    for p0, p1, p2, p3 in [
        ((788.1, 340.9), (782.3, 345.4), (680.0, 403.0), (680.0, 531.1)),
        ((680.0, 531.1), (680.0, 679.3), (810.1, 731.7), (814.0, 733.0)),
        ((814.0, 733.0), (812.9, 736.5), (793.3, 804.6), (745.3, 874.6)),
        ((745.3, 874.6), (702.5, 936.2), (657.8, 997.6), (589.8, 997.6)),
        ((589.8, 997.6), (521.8, 997.6), (504.3, 958.2), (425.7, 958.2)),
        ((425.7, 958.2), (349.1, 958.2), (321.9, 998.9), (259.7, 998.9)),
        ((259.7, 998.9), (197.5, 998.9), (154.1, 942.0), (104.2, 872.0)),
        ((104.2, 872.0), (46.4, 789.7), (0.0, 661.9), (0.0, 540.7)),
        ((0.0, 540.7), (0.0, 346.3), (126.4, 243.1), (250.8, 243.1)),
        ((250.8, 243.1), (316.9, 243.1), (372.0, 286.5), (413.5, 286.5)),
        ((413.5, 286.5), (453.0, 286.5), (514.6, 240.5), (589.8, 240.5)),
        ((589.8, 240.5), (618.3, 240.5), (720.7, 243.1), (788.1, 340.9)),
    ]:
        body.extend(cubic_bezier(pt(*p0), pt(*p1), pt(*p2), pt(*p3)))
    d.polygon(body, fill=255)

    leaf = []
    for p0, p1, p2, p3 in [
        ((554.1, 159.4), (585.2, 122.5), (607.2, 71.3), (607.2, 20.1)),
        ((607.2, 20.1), (607.2, 13.0), (606.6, 5.8), (605.3, 0.0)),
        ((605.3, 0.0), (554.7, 1.9), (494.5, 33.7), (458.2, 75.8)),
        ((458.2, 75.8), (429.7, 108.2), (403.1, 160.1), (403.1, 211.9)),
        ((403.1, 211.9), (403.1, 219.7), (404.4, 227.5), (405.0, 230.0)),
        ((405.0, 230.0), (408.2, 230.6), (413.4, 231.3), (418.6, 231.3)),
        ((418.6, 231.3), (464.0, 231.3), (521.1, 200.9), (554.1, 159.4)),
    ]:
        leaf.extend(cubic_bezier(pt(*p0), pt(*p1), pt(*p2), pt(*p3)))
    d.polygon(leaf, fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_calm_android_icon(size: int = OS_ICON_PX) -> Image.Image:
    """Razor-sharp 4x supersampled vector recreation of fatelessdev/rEFInd-calm/icons/os_android.png."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)

    cx = S * 0.50
    half_w = S * 0.300
    base_y = S * 0.850
    torso_h = S * 0.240
    neck_gap = S * 0.028
    head_base_y = base_y - torso_h - neck_gap
    head_ry = S * 0.285

    # Upper torso rounded at bottom corners (exact rEFInd-calm os_android silhouette)
    rad_bot = S * 0.026
    d.rounded_rectangle([cx - half_w, base_y - torso_h, cx + half_w, base_y], radius=rad_bot, fill=255)
    d.rectangle([cx - half_w, base_y - torso_h, cx + half_w, base_y - torso_h + rad_bot], fill=255)

    # Semicircular Android head dome
    d.pieslice([cx - half_w, head_base_y - head_ry, cx + half_w, head_base_y + head_ry], start=180, end=360, fill=255)

    # Antennas
    ant_w = S * 0.026
    for sign in (-1, 1):
        ang = math.radians(59)
        x0 = cx + sign * (half_w * 0.48)
        y0 = head_base_y - head_ry * 0.78
        length = S * 0.145
        x1 = x0 + sign * math.cos(ang) * length
        y1 = y0 - math.sin(ang) * length
        d.line([(x0, y0), (x1, y1)], fill=255, width=int(ant_w))
        rc = ant_w / 2.0
        d.ellipse([x1 - rc, y1 - rc, x1 + rc, y1 + rc], fill=255)
        d.ellipse([x0 - rc, y0 - rc, x0 + rc, y0 + rc], fill=255)

    # Crisp circular transparent eyes
    eye_r = S * 0.036
    eye_y = head_base_y - head_ry * 0.45
    eye_dx = half_w * 0.44
    for sign in (-1, 1):
        ex = cx + sign * eye_dx
        d.ellipse([ex - eye_r, eye_y - eye_r, ex + eye_r, eye_y + eye_r], fill=0)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_png_alpha_aligned(png_path: Path, size: int, fill_frac: float = 0.68, baseline_frac: float = 0.85) -> Image.Image:
    """Extract clean alpha from an original rEFInd-calm PNG icon, scaled smoothly & baseline-aligned."""
    im = Image.open(png_path).convert("RGBA")
    alpha = im.split()[3]
    bbox = alpha.getbbox()
    if bbox:
        alpha = alpha.crop(bbox)
    w, h = alpha.size
    target_m = int(round(size * fill_frac))
    scale = target_m / max(w, h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = alpha.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (size, size), 0)
    ox = (size - nw) // 2
    oy = int(round(size * baseline_frac)) - nh if baseline_frac is not None else (size - nh) // 2
    oy = max(0, min(size - nh, oy))
    canvas.paste(resized, (ox, oy))
    return canvas


def render_bold_fastboot_util(size: int = UT_ICON_PX) -> Image.Image:
    """Solid bold flat-white lightning bolt matching rEFInd-calm's bold func_reset/shutdown/firmware."""
    ss = 6
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    pts = [
        (S * 0.56, S * 0.14),
        (S * 0.22, S * 0.54),
        (S * 0.48, S * 0.54),
        (S * 0.43, S * 0.86),
        (S * 0.78, S * 0.46),
        (S * 0.52, S * 0.46),
    ]
    d.polygon(pts, fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_bar_big(w: int = BAR_BIG_W, h: int = BAR_BIG_H) -> Image.Image:
    """Signature fatelessdev/rEFInd-calm white horizontal selection bar (selection_big.png)."""
    ss = 6
    img = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=(h * ss) // 2, fill=255)
    return img.resize((w, h), Image.Resampling.LANCZOS)


def render_tri_small(w: int = TRI_SM_W, h: int = TRI_SM_H) -> Image.Image:
    """Signature fatelessdev/rEFInd-calm white upward selection triangle (selection_small.png)."""
    ss = 8
    W, H = w * ss, h * ss
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    pad = ss * 0.8
    d.polygon([(W * 0.50, pad), (W - pad, H - pad), (pad, H - pad)], fill=255)
    return img.resize((w, h), Image.Resampling.LANCZOS)


def sample_clean_bg_grid(bg_path: Path, gw: int = BG_GRID_W, gh: int = BG_GRID_H) -> bytes:
    """Load rEFInd-calm background.png, seamlessly erase baked-in 'rEFInd' sky watermark, and sample 128x90 RGB grid."""
    bg = Image.open(bg_path).convert("RGB")
    arr = np.array(bg, dtype=np.float32)
    h, w, _ = arr.shape
    # Erase baked-in "rEFInd" text in top-center sky (x=832..1088, y=188..252 on 1920x1080)
    x0 = int(round(w * (832.0 / 1920.0)))
    x1 = int(round(w * (1088.0 / 1920.0)))
    y0 = int(round(h * (188.0 / 1080.0)))
    y1 = int(round(h * (252.0 / 1080.0)))
    if y0 > 0 and y1 + 1 < h and x1 < w:
        top_row = arr[y0 - 1, x0:x1 + 1]
        bot_row = arr[y1 + 1, x0:x1 + 1]
        for y in range(y0, y1 + 1):
            t = (y - y0) / max(1, (y1 - y0))
            arr[y, x0:x1 + 1] = top_row * (1.0 - t) + bot_row * t
    clean_im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    small = clean_im.resize((gw, gh), Image.Resampling.LANCZOS)
    return small.tobytes()


def rle_encode_alpha2(img: Image.Image) -> bytes:
    raw = img.get_flattened_data() if hasattr(img, "get_flattened_data") else img.getdata()
    pixels = [(v + 42) // 85 for v in raw]
    out = bytearray()
    i = 0
    n = len(pixels)
    while i < n:
        a = pixels[i]
        run = 1
        while i + run < n and pixels[i + run] == a and run < 64:
            run += 1
        out.append(((run - 1) << 2) | a)
        i += run
    return bytes(out)


def fmt_c_bytes(data: bytes) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        lines.append("  " + ", ".join(f"0x{b:02X}" for b in chunk) + ",")
    return "\n".join(lines)


def generate_header(orig_assets: Path, assets_dir: Path, out_path: Path):
    orig = orig_assets.read_text(encoding="utf-8")

    os_icons = [
        render_apple_icon(OS_ICON_PX),
        render_png_alpha_aligned(assets_dir / "os_ubuntu.png", OS_ICON_PX, fill_frac=0.62, baseline_frac=0.85),
        render_calm_android_icon(OS_ICON_PX),
        render_png_alpha_aligned(assets_dir / "os_unknown.png", OS_ICON_PX, fill_frac=0.60, baseline_frac=0.85),
    ]
    ut_icons = [
        render_png_alpha_aligned(assets_dir / "func_reset.png", UT_ICON_PX, fill_frac=0.72, baseline_frac=None),
        render_png_alpha_aligned(assets_dir / "func_shutdown.png", UT_ICON_PX, fill_frac=0.70, baseline_frac=None),
        render_bold_fastboot_util(UT_ICON_PX),
        render_png_alpha_aligned(assets_dir / "func_firmware.png", UT_ICON_PX, fill_frac=0.70, baseline_frac=None),
    ]
    bar_big = render_bar_big(BAR_BIG_W, BAR_BIG_H)
    tri_sm = render_tri_small(TRI_SM_W, TRI_SM_H)
    bg_grid = sample_clean_bg_grid(assets_dir / "background.png", BG_GRID_W, BG_GRID_H)
    assert len(bg_grid) == BG_GRID_W * BG_GRID_H * 3

    blob = bytearray()
    os_offs = []
    for im in os_icons:
        os_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    ut_offs = []
    for im in ut_icons:
        ut_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    bar_big_off = len(blob)
    blob.extend(rle_encode_alpha2(bar_big))
    tri_sm_off = len(blob)
    blob.extend(rle_encode_alpha2(tri_sm))

    out = orig
    out, n_os_px = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n_os_px == 1
    out, n_ut_px = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n_ut_px == 1

    extra_defs = (
        f"#define CALM_BAR_BIG_W     {BAR_BIG_W}U\n"
        f"#define CALM_BAR_BIG_H     {BAR_BIG_H}U\n"
        f"#define CALM_BAR_BIG_OFF   {bar_big_off}U\n"
        f"#define CALM_TRI_SM_W      {TRI_SM_W}U\n"
        f"#define CALM_TRI_SM_H      {TRI_SM_H}U\n"
        f"#define CALM_TRI_SM_OFF    {tri_sm_off}U\n"
        f"#define CALM_BG_GRID_W     {BG_GRID_W}U\n"
        f"#define CALM_BG_GRID_H     {BG_GRID_H}U\n"
        f"#define PickerUIconInstall PickerUIconLang\n"
    )
    out, n_notice = re.subn(
        r"(#define PICKER_NOTICE_COUNT\s+\d+U)",
        r"\1\n" + extra_defs.rstrip("\n"),
        out,
        count=1,
    )
    assert n_notice == 1

    out, n1 = re.subn(
        r"STATIC CONST UINT32 gPickerOsIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerOsIconOff[4] = {{ {', '.join(f'{x}U' for x in os_offs)} }};",
        out,
    )
    assert n1 == 1
    out, n2 = re.subn(
        r"STATIC CONST UINT32 gPickerUtilIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerUtilIconOff[4] = {{ {', '.join(f'{x}U' for x in ut_offs)} }};",
        out,
    )
    assert n2 == 1

    bg_array = (
        f"\nSTATIC CONST UINT8 gCalmBgGrid[{len(bg_grid)}] = {{\n"
        f"{fmt_c_bytes(bg_grid)}\n"
        f"}};\n"
    )
    out, n3 = re.subn(
        r"STATIC CONST UINT8 gPickerIconRle\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT8 gPickerIconRle[{len(blob)}] = {{\n{fmt_c_bytes(bytes(blob))}\n}};" + bg_array,
        out,
        flags=re.DOTALL,
    )
    assert n3 == 1

    out_path.write_text(out, encoding="utf-8", newline="\n")
    print(f"[OK] Generated {out_path} (RLE icon blob = {len(blob)} bytes, BG grid = {len(bg_grid)} bytes)")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orig-assets", type=Path, required=True, help="Upstream PickerAssets.h to preserve fonts/notices from")
    parser.add_argument("--assets-dir", type=Path, default=here / "assets", help="Directory containing rEFInd-calm PNGs")
    parser.add_argument("--out", type=Path, default=here / "PickerAssets.h", help="Output PickerAssets.h path")
    args = parser.parse_args()
    generate_header(args.orig_assets, args.assets_dir, args.out)


if __name__ == "__main__":
    main()
