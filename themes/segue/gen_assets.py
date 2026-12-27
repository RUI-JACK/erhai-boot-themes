#!/usr/bin/env python3
"""Generate Segue-themed PickerAssets.h from an upstream PickerAssets.h + local refind-segue icons."""
import argparse
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw

OS_ICON_PX = 320
UT_ICON_PX = 84
PILL_BIG_W, PILL_BIG_H = 108, 12
PILL_SM_W, PILL_SM_H = 48, 8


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
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    scale = S * 0.78 / 1000.0
    ox = (S - 814.0 * scale) / 2.0
    oy = S * 0.88 - 1000.0 * scale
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
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    rx = S * 0.415
    ry = S * 0.395
    lip = S * 0.022
    base_y = S * 0.88 - lip
    d.pieslice([cx - rx, base_y - ry, cx + rx, base_y + ry], start=180, end=360, fill=255)
    d.rounded_rectangle([cx - rx, base_y - lip, cx + rx, base_y + lip], radius=lip, fill=255)
    ant_w = S * 0.040
    for sign in (-1, 1):
        ang = math.radians(60)
        x0 = cx + sign * (rx * 0.44)
        y0 = base_y - ry * 0.76
        length = S * 0.23
        x1 = x0 + sign * math.cos(ang) * length
        y1 = y0 - math.sin(ang) * length
        d.line([(x0, y0), (x1, y1)], fill=255, width=int(ant_w))
        rc = ant_w / 2.0
        d.ellipse([x1 - rc, y1 - rc, x1 + rc, y1 + rc], fill=255)
        d.ellipse([x0 - rc, y0 - rc, x0 + rc, y0 + rc], fill=255)
    eye_r = S * 0.038
    eye_y = base_y - ry * 0.43
    eye_dx = rx * 0.45
    for sign in (-1, 1):
        ex = cx + sign * eye_dx
        d.ellipse([ex - eye_r, eye_y - eye_r, ex + eye_r, eye_y + eye_r], fill=0)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_ubuntu_icon(size: int = OS_ICON_PX) -> Image.Image:
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    r_outer = S * 0.34
    cy = S * 0.88 - r_outer - S * 0.04
    ring_w = S * 0.095
    d.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=255)
    r_in = r_outer - ring_w
    d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=0)
    node_r = S * 0.085
    gap_r = node_r + S * 0.032
    for deg in (180, 60, 300):
        rad = math.radians(deg)
        nx = cx + math.cos(rad) * (r_outer - ring_w * 0.45)
        ny = cy + math.sin(rad) * (r_outer - ring_w * 0.45)
        d.ellipse([nx - gap_r, ny - gap_r, nx + gap_r, ny + gap_r], fill=0)
        d.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_generic_os_icon(size: int = OS_ICON_PX) -> Image.Image:
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    cx = S * 0.50
    r = S * 0.30
    cy = S * 0.88 - r
    w = int(S * 0.045)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=255, width=w)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_segue_util_from_png(png_path: Path, size: int = UT_ICON_PX) -> Image.Image:
    im = Image.open(png_path).convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    w, h = im.size
    m = max(w, h)
    pad_m = int(round(m / 0.80))
    canvas = Image.new("RGBA", (pad_m, pad_m), (0, 0, 0, 0))
    canvas.paste(im, ((pad_m - w) // 2, (pad_m - h) // 2))
    canvas = canvas.resize((size, size), Image.Resampling.LANCZOS)
    return canvas.split()[3]


def render_fastboot_util(size: int = UT_ICON_PX) -> Image.Image:
    ss = 4
    S = size * ss
    img = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(img)
    w = max(2, int(round(S * 0.056)))
    pts = [
        (S * 0.58, S * 0.11),
        (S * 0.21, S * 0.54),
        (S * 0.49, S * 0.54),
        (S * 0.42, S * 0.89),
        (S * 0.79, S * 0.46),
        (S * 0.51, S * 0.46),
        (S * 0.58, S * 0.11),
    ]
    d.line(pts, fill=255, width=w, joint="curve")
    r = w / 2.2
    for x, y in pts[:-1]:
        d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_pill(w: int, h: int) -> Image.Image:
    ss = 4
    img = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=(h * ss) // 2, fill=255)
    return img.resize((w, h), Image.Resampling.LANCZOS)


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
        render_segue_util_from_png(assets_dir / "func_reset.png", UT_ICON_PX),
        render_segue_util_from_png(assets_dir / "func_shutdown.png", UT_ICON_PX),
        render_fastboot_util(UT_ICON_PX),
        render_segue_util_from_png(assets_dir / "func_firmware.png", UT_ICON_PX),
    ]
    pill_big = render_pill(PILL_BIG_W, PILL_BIG_H)
    pill_sm = render_pill(PILL_SM_W, PILL_SM_H)

    blob = bytearray()
    os_offs = []
    for im in os_icons:
        os_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    ut_offs = []
    for im in ut_icons:
        ut_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    pill_big_off = len(blob)
    blob.extend(rle_encode_alpha2(pill_big))
    pill_sm_off = len(blob)
    blob.extend(rle_encode_alpha2(pill_sm))

    out = orig
    out, n_os_px = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n_os_px == 1, f"Expected 1 PICKER_OS_ICON_PX replacement, got {n_os_px}"
    out, n_ut_px = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n_ut_px == 1, f"Expected 1 PICKER_UT_ICON_PX replacement, got {n_ut_px}"

    extra_defs = (
        f"#define SEGUE_PILL_BIG_W   {PILL_BIG_W}U\n"
        f"#define SEGUE_PILL_BIG_H   {PILL_BIG_H}U\n"
        f"#define SEGUE_PILL_SM_W    {PILL_SM_W}U\n"
        f"#define SEGUE_PILL_SM_H    {PILL_SM_H}U\n"
        f"#define SEGUE_PILL_BIG_OFF {pill_big_off}U\n"
        f"#define SEGUE_PILL_SM_OFF  {pill_sm_off}U\n"
        f"#define PickerUIconInstall PickerUIconLang\n"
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
    out, n3 = re.subn(
        r"STATIC CONST UINT8 gPickerIconRle\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT8 gPickerIconRle[{len(blob)}] = {{\n{fmt_c_bytes(bytes(blob))}\n}};",
        out,
        flags=re.DOTALL,
    )
    assert n3 == 1, f"Expected 1 gPickerIconRle replacement, got {n3}"

    out_path.write_text(out, encoding="utf-8", newline="\n")
    print(f"[OK] Generated {out_path} (RLE icon blob = {len(blob)} bytes)")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orig-assets", type=Path, required=True, help="Upstream PickerAssets.h to preserve fonts/notices from")
    parser.add_argument("--assets-dir", type=Path, default=here / "assets", help="Directory containing refind-segue PNG icons")
    parser.add_argument("--out", type=Path, default=here / "PickerAssets.h", help="Output PickerAssets.h path")
    args = parser.parse_args()
    generate_header(args.orig_assets, args.assets_dir, args.out)


if __name__ == "__main__":
    main()
