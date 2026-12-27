#!/usr/bin/env python3
"""Generate rEFInd-minimal themed PickerAssets.h from upstream PickerAssets.h + minimal assets.

Visual fidelity to evanpurkhiser/rEFInd-minimal:
  - 48x34 RGB control grid sampled from original background.png (Minimalist Wallpaper by LeonardoAlanB),
    bilinear-upscaled + Bayer-dithered at native 3392x2400 in C (mean error < 0.7/255, ~4.9 KB).
  - Crisp 4x-supersampled flat monochrome charcoal OS silhouettes (288x288, aligned baseline at 86%).
  - Signature upward solid triangle selection indicator (selection_big.png -> 34x18 crisp AA triangle).
  - Delicate minimalist thin-stroke utility glyphs (76x76: Reset, Shutdown, Fastboot, Install & Update).
"""
import argparse
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw

OS_ICON_PX = 288
UT_ICON_PX = 76
TRI_BIG_W, TRI_BIG_H = 34, 18
BG_GRID_W, BG_GRID_H = 48, 34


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
    """Flat charcoal Apple silhouette matching rEFInd-minimal/icons/os_mac.png proportions."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    scale = S * 0.74 / 1000.0
    ox = (S - 814.0 * scale) / 2.0
    oy = S * 0.86 - 1000.0 * scale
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


def render_android_icon(size: int = OS_ICON_PX) -> Image.Image:
    """Matching flat charcoal Android robot head silhouette (visual mass & baseline aligned to Apple)."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    rx = S * 0.370
    ry = S * 0.352
    lip = S * 0.020
    base_y = S * 0.86 - lip
    d.pieslice([cx - rx, base_y - ry, cx + rx, base_y + ry], start=180, end=360, fill=255)
    d.rounded_rectangle([cx - rx, base_y - lip, cx + rx, base_y + lip], radius=lip, fill=255)
    ant_w = S * 0.036
    for sign in (-1, 1):
        ang = math.radians(60)
        x0 = cx + sign * (rx * 0.44)
        y0 = base_y - ry * 0.76
        length = S * 0.210
        x1 = x0 + sign * math.cos(ang) * length
        y1 = y0 - math.sin(ang) * length
        d.line([(x0, y0), (x1, y1)], fill=255, width=int(ant_w))
        rc = ant_w / 2.0
        d.ellipse([x1 - rc, y1 - rc, x1 + rc, y1 + rc], fill=255)
        d.ellipse([x0 - rc, y0 - rc, x0 + rc, y0 + rc], fill=255)
    eye_r = S * 0.034
    eye_y = base_y - ry * 0.43
    eye_dx = rx * 0.45
    for sign in (-1, 1):
        ex = cx + sign * eye_dx
        d.ellipse([ex - eye_r, eye_y - eye_r, ex + eye_r, eye_y + eye_r], fill=0)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_ubuntu_icon(size: int = OS_ICON_PX) -> Image.Image:
    """Matching flat charcoal Ubuntu circle-of-friends silhouette (like rEFInd-minimal/icons/os_ubuntu.png)."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    r_outer = S * 0.32
    cy = S * 0.86 - r_outer - S * 0.03
    ring_w = S * 0.088
    d.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=255)
    r_in = r_outer - ring_w
    d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=0)
    node_r = S * 0.078
    gap_r = node_r + S * 0.030
    for deg in (180, 60, 300):
        rad = math.radians(deg)
        nx = cx + math.cos(rad) * (r_outer - ring_w * 0.45)
        ny = cy + math.sin(rad) * (r_outer - ring_w * 0.45)
        d.ellipse([nx - gap_r, ny - gap_r, nx + gap_r, ny + gap_r], fill=0)
        d.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_generic_os_icon(size: int = OS_ICON_PX) -> Image.Image:
    """Clean minimalist disc-with-dot silhouette."""
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    r = S * 0.28
    cy = S * 0.86 - r - S * 0.03
    w = int(S * 0.044)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=255, width=w)
    ri = S * 0.055
    d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _draw_thick_arc(d: ImageDraw.ImageDraw, cx, cy, r, start_deg, end_deg, stroke_w, steps=160):
    pts = []
    for i in range(steps + 1):
        ang = math.radians(start_deg + (end_deg - start_deg) * (i / steps))
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    d.line(pts, fill=255, width=stroke_w, joint="curve")
    cap = stroke_w / 2.0
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - cap, py - cap, px + cap, py + cap], fill=255)
    return pts


def render_util_reset(size: int = UT_ICON_PX) -> Image.Image:
    """Delicate minimalist thin-stroke circular reboot arrow."""
    ss = 6
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = cy = S * 0.50
    r = S * 0.315
    w = max(3, int(round(S * 0.052)))
    # 290-degree clockwise arc ending at top-right (-55 deg)
    pts = _draw_thick_arc(d, cx, cy, r, start_deg=15, end_deg=305, stroke_w=w)
    # Crisp clean V arrowhead at arc end (305 deg = -55 deg)
    ex, ey = pts[-1]
    cap = w / 2.0
    # Tangent at 305 deg clockwise points toward (305+90)=35 deg
    head_len = S * 0.145
    for delta in (148, 222):
        ang = math.radians(305 + 90 + delta)
        hx = ex + math.cos(ang) * head_len
        hy = ey + math.sin(ang) * head_len
        d.line([(ex, ey), (hx, hy)], fill=255, width=w)
        d.ellipse([hx - cap, hy - cap, hx + cap, hy + cap], fill=255)
    d.ellipse([ex - cap, ey - cap, ex + cap, ey + cap], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_util_shutdown(size: int = UT_ICON_PX) -> Image.Image:
    """Delicate minimalist thin-stroke power button symbol."""
    ss = 6
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = cy = S * 0.50
    r = S * 0.315
    w = max(3, int(round(S * 0.052)))
    # Open top circle (-52 deg clockwise around to +232 deg)
    _draw_thick_arc(d, cx, cy + S * 0.02, r, start_deg=-52, end_deg=232, stroke_w=w)
    # Vertical stem at top center
    cap = w / 2.0
    y0 = cy - r - S * 0.055
    y1 = cy - S * 0.035
    d.line([(cx, y0), (cx, y1)], fill=255, width=w)
    d.ellipse([cx - cap, y0 - cap, cx + cap, y0 + cap], fill=255)
    d.ellipse([cx - cap, y1 - cap, cx + cap, y1 + cap], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_util_fastboot(size: int = UT_ICON_PX) -> Image.Image:
    """Delicate minimalist thin-stroke lightning bolt (Fastboot)."""
    ss = 6
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    w = max(3, int(round(S * 0.050)))
    pts = [
        (S * 0.57, S * 0.14),
        (S * 0.25, S * 0.53),
        (S * 0.49, S * 0.53),
        (S * 0.43, S * 0.86),
        (S * 0.75, S * 0.47),
        (S * 0.51, S * 0.47),
        (S * 0.57, S * 0.14),
    ]
    d.line(pts, fill=255, width=w, joint="curve")
    cap = w / 2.1
    for x, y in pts[:-1]:
        d.ellipse([x - cap, y - cap, x + cap, y + cap], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_util_install(size: int = UT_ICON_PX) -> Image.Image:
    """Delicate minimalist thin-stroke 8-tooth gear (Install & Update)."""
    ss = 6
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = cy = S * 0.50
    w = max(3, int(round(S * 0.050)))
    r_inner = S * 0.120
    r_ring = S * 0.265
    r_tooth_out = S * 0.355
    # Center ring
    d.ellipse([cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], outline=255, width=w)
    # Main gear circle
    d.ellipse([cx - r_ring, cy - r_ring, cx + r_ring, cy + r_ring], outline=255, width=w)
    # 8 crisp radial teeth sticking cleanly out from the outer ring
    cap = w * 0.55
    for k in range(8):
        ang = math.radians(k * 45.0)
        x0 = cx + math.cos(ang) * (r_ring - w * 0.15)
        y0 = cy + math.sin(ang) * (r_ring - w * 0.15)
        x1 = cx + math.cos(ang) * r_tooth_out
        y1 = cy + math.sin(ang) * r_tooth_out
        d.line([(x0, y0), (x1, y1)], fill=255, width=int(round(w * 1.15)))
        d.ellipse([x1 - cap, y1 - cap, x1 + cap, y1 + cap], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_selection_triangle(w: int = TRI_BIG_W, h: int = TRI_BIG_H) -> Image.Image:
    """Signature evanpurkhiser/rEFInd-minimal upward solid triangle indicator (selection_big.png)."""
    ss = 8
    W, H = w * ss, h * ss
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    # Clean crisp isosceles triangle pointing up, tiny 1px outer margin for clean AA
    pad_x = ss * 1.0
    pad_y = ss * 0.8
    pts = [
        (W * 0.50, pad_y),
        (W - pad_x, H - pad_y),
        (pad_x, H - pad_y),
    ]
    d.polygon(pts, fill=255)
    return img.resize((w, h), Image.Resampling.LANCZOS)


def sample_bg_grid(bg_path: Path, gw: int = BG_GRID_W, gh: int = BG_GRID_H) -> bytes:
    """Sample evanpurkhiser/rEFInd-minimal background.png into a compact 48x34 RGB bilinear control grid."""
    bg = Image.open(bg_path).convert("RGB")
    small = bg.resize((gw, gh), Image.Resampling.LANCZOS)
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
        render_ubuntu_icon(OS_ICON_PX),
        render_android_icon(OS_ICON_PX),
        render_generic_os_icon(OS_ICON_PX),
    ]
    ut_icons = [
        render_util_reset(UT_ICON_PX),
        render_util_shutdown(UT_ICON_PX),
        render_util_fastboot(UT_ICON_PX),
        render_util_install(UT_ICON_PX),
    ]
    tri_big = render_selection_triangle(TRI_BIG_W, TRI_BIG_H)
    bg_grid = sample_bg_grid(assets_dir / "background.png", BG_GRID_W, BG_GRID_H)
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
    tri_big_off = len(blob)
    blob.extend(rle_encode_alpha2(tri_big))

    out = orig
    out, n_os_px = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n_os_px == 1, f"Expected 1 PICKER_OS_ICON_PX replacement, got {n_os_px}"
    out, n_ut_px = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n_ut_px == 1, f"Expected 1 PICKER_UT_ICON_PX replacement, got {n_ut_px}"

    extra_defs = (
        f"#define MINIMAL_TRI_BIG_W    {TRI_BIG_W}U\n"
        f"#define MINIMAL_TRI_BIG_H    {TRI_BIG_H}U\n"
        f"#define MINIMAL_TRI_BIG_OFF  {tri_big_off}U\n"
        f"#define MINIMAL_BG_GRID_W    {BG_GRID_W}U\n"
        f"#define MINIMAL_BG_GRID_H    {BG_GRID_H}U\n"
        f"#define PickerUIconInstall   PickerUIconLang\n"
    )
    out, n_notice = re.subn(
        r"(#define PICKER_NOTICE_COUNT\s+\d+U)",
        r"\1\n" + extra_defs.rstrip("\n"),
        out,
        count=1,
    )
    assert n_notice == 1, f"Expected 1 PICKER_NOTICE_COUNT anchor, got {n_notice}"

    out, n1 = re.subn(
        r"STATIC CONST UINT32 gPickerOsIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerOsIconOff[4] = {{ {', '.join(f'{x}U' for x in os_offs)} }};",
        out,
    )
    assert n1 == 1, f"Expected 1 gPickerOsIconOff replacement, got {n1}"
    out, n2 = re.subn(
        r"STATIC CONST UINT32 gPickerUtilIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerUtilIconOff[4] = {{ {', '.join(f'{x}U' for x in ut_offs)} }};",
        out,
    )
    assert n2 == 1, f"Expected 1 gPickerUtilIconOff replacement, got {n2}"

    bg_array = (
        f"\nSTATIC CONST UINT8 gMinimalBgGrid[{len(bg_grid)}] = {{\n"
        f"{fmt_c_bytes(bg_grid)}\n"
        f"}};\n"
    )
    out, n3 = re.subn(
        r"STATIC CONST UINT8 gPickerIconRle\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT8 gPickerIconRle[{len(blob)}] = {{\n{fmt_c_bytes(bytes(blob))}\n}};" + bg_array,
        out,
        flags=re.DOTALL,
    )
    assert n3 == 1, f"Expected 1 gPickerIconRle replacement, got {n3}"

    out_path.write_text(out, encoding="utf-8", newline="\n")
    print(f"[OK] Generated {out_path} (RLE icon blob = {len(blob)} bytes, BG grid = {len(bg_grid)} bytes)")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orig-assets", type=Path, required=True, help="Upstream PickerAssets.h to preserve fonts/notices from")
    parser.add_argument("--assets-dir", type=Path, default=here / "assets", help="Directory containing rEFInd-minimal background.png")
    parser.add_argument("--out", type=Path, default=here / "PickerAssets.h", help="Output PickerAssets.h path")
    args = parser.parse_args()
    generate_header(args.orig_assets, args.assets_dir, args.out)


if __name__ == "__main__":
    main()
