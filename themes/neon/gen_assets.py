#!/usr/bin/env python3
"""Generate Vice City / Synthwave neon-theme PickerAssets.h (2-byte 256-RGBA palette RLE)."""
import argparse
import math
from pathlib import Path
import random
import re
import sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

OS_ICON_PX = 320
UT_ICON_PX = 104
SEL_BIG_PX = 400
SEL_SM_PX = 148
BADGE_W, BADGE_H = 380, 128
PALM_W, PALM_H = 740, 1280  # Left & right framing palm tree silhouettes (2-bit RLE alpha!)

PINK = (255, 92, 176)
VIOLET = (170, 110, 255)
PEACH = (255, 196, 120)
CORE = (255, 240, 250)


def vgradient(size, stops):
    w, h = size
    col = Image.new("RGB", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= t <= p1:
                k = (t - p0) / max(1e-6, p1 - p0)
                px[0, y] = tuple(int(a + (b - a) * k) for a, b in zip(c0, c1))
                break
    return col.resize((w, h))


def glow_mask(mask, color, radius, strength=1.0):
    a = mask.filter(ImageFilter.GaussianBlur(radius))
    if strength != 1.0:
        a = a.point(lambda v: min(255, int(v * strength)))
    out = Image.new("RGBA", mask.size, color + (0,))
    out.putalpha(a)
    return out


def neon_tube(mask, color, core=CORE, radius=None):
    r = radius or max(2, mask.width // 40)
    img = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    img.alpha_composite(glow_mask(mask, color, r * 2.2, 1.5))
    img.alpha_composite(glow_mask(mask, color, r * 0.8, 1.7))
    solid = Image.new("RGBA", mask.size, color + (0,))
    solid.putalpha(mask)
    img.alpha_composite(solid)
    inner = mask.filter(ImageFilter.MinFilter(3))
    c = Image.new("RGBA", mask.size, core + (0,))
    c.putalpha(inner.point(lambda v: int(v * 0.85)))
    img.alpha_composite(c)
    return img


def make_selection_frame(size: int, radius: int, line: int) -> Image.Image:
    s4 = size * 4
    inset = int(s4 * 0.10)

    def frame(off, width):
        m = Image.new("L", (s4, s4), 0)
        ImageDraw.Draw(m).rounded_rectangle(
            [inset + off, inset + off, s4 - inset - off, s4 - inset - off],
            radius=max(4, radius * 4 - off),
            outline=255,
            width=width,
        )
        return m.resize((size, size), Image.Resampling.LANCZOS)

    outer = frame(0, line * 4)
    inner = frame(line * 4 + line * 6, max(4, line * 2))

    shim4 = Image.new("L", (s4, s4), 0)
    ImageDraw.Draw(shim4).rounded_rectangle([inset, inset, s4 - inset, s4 - inset], radius=radius * 4, fill=255)
    shim_mask = shim4.resize((size, size), Image.Resampling.LANCZOS)
    shimmer = vgradient((size, size), [(0, (255, 120, 200)), (1, (150, 90, 255))]).convert("RGBA")
    fade = Image.linear_gradient("L").resize((size, size)).point(lambda v: 40 + v // 6)
    shimmer.putalpha(ImageChops.multiply(shim_mask, fade))

    tint = vgradient((size, size), [(0, PINK), (1, VIOLET)]).convert("RGBA")
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(shimmer)
    both = ImageChops.lighter(outer, inner)
    for r, k in ((line * 2.8, 1.25), (line * 1.1, 1.65)):
        g = tint.copy()
        g.putalpha(both.filter(ImageFilter.GaussianBlur(r)).point(lambda v, k=k: min(255, int(v * k))))
        out.alpha_composite(g)
    tube = tint.copy()
    tube.putalpha(outer)
    out.alpha_composite(tube)
    thin = tint.copy()
    thin.putalpha(inner.point(lambda v: int(v * 0.75)))
    out.alpha_composite(thin)
    core = Image.new("RGBA", (size, size), CORE + (0,))
    core.putalpha(outer.filter(ImageFilter.MinFilter(3)).point(lambda v: int(v * 0.8)))
    out.alpha_composite(core)
    return out


def make_top_badge(font_path: Path) -> Image.Image:
    im = Image.new("RGBA", (BADGE_W, BADGE_H), (0, 0, 0, 0))
    # Striped sunset sun mark
    sz = 68
    m = Image.new("L", (sz * 4, sz * 4), 0)
    d = ImageDraw.Draw(m)
    s = sz * 4
    d.ellipse([0, 0, s - 1, s - 1], fill=255)
    for i, f in enumerate((0.56, 0.68, 0.79, 0.89)):
        hgt = s * (0.03 + 0.012 * i)
        d.rectangle([0, s * f, s, s * f + hgt], fill=0)
    m = m.resize((sz, sz), Image.Resampling.LANCZOS)
    grad = vgradient((sz, sz), [(0, PEACH), (0.55, PINK), (1, VIOLET)]).convert("RGBA")
    grad.putalpha(m)
    pad = sz // 2
    sun = Image.new("RGBA", (sz + 2 * pad, sz + 2 * pad), (0, 0, 0, 0))
    big = Image.new("L", sun.size, 0)
    big.paste(m, (pad, pad))
    sun.alpha_composite(glow_mask(big, PINK, sz / 6, 1.2))
    sun.alpha_composite(grad, (pad, pad))
    im.alpha_composite(sun, (0, (BADGE_H - sun.height) // 2))

    # Audiowide neon "neon" title
    f = ImageFont.truetype(str(font_path), 54)
    tmp = ImageDraw.Draw(Image.new("L", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), "neon", font=f)
    tpad = 24
    tm = Image.new("L", (r - l + 2 * tpad, b - t + 2 * tpad), 0)
    ImageDraw.Draw(tm).text((tpad - l, tpad - t), "neon", font=f, fill=255)
    nt = neon_tube(tm, PINK, radius=6)
    im.alpha_composite(nt, (sun.width - 14, (BADGE_H - nt.height) // 2))
    return im


def make_palm_silhouette(restyle_mod, mirror: bool) -> Image.Image:
    """Render graceful Vice City framing palm silhouettes on a PALM_W x PALM_H alpha mask."""
    s2 = (PALM_W * 2, PALM_H * 2)
    m = Image.new("L", s2, 0)
    d = ImageDraw.Draw(m)
    rnd = random.Random(2026 if not mirror else 2077)
    w, h = s2
    if not mirror:
        # Two swaying tropical palms emerging from bottom-left edge
        restyle_mod.palm(d, w * 0.14, h * 1.02, h * 0.80, 0.24, rnd)
        restyle_mod.palm(d, w * 0.36, h * 1.04, h * 0.54, 0.18, rnd)
    else:
        restyle_mod.palm(d, w * 0.86, h * 1.02, h * 0.76, -0.22, rnd)
        restyle_mod.palm(d, w * 0.66, h * 1.04, h * 0.48, -0.16, rnd)
    return m.resize((PALM_W, PALM_H), Image.Resampling.LANCZOS)


def build_rgba_palette(images: list[Image.Image]) -> list[tuple[int, int, int, int]]:
    """Build 256-entry RGBA palette:
    0        : fully transparent (0,0,0,0)
    1..191   : opaque/near-opaque RGB colors quantized across all images via Pillow FASTOCTREE
    192..255 : 8 neon glow colors x 8 alpha bands for smooth translucent neon bloom!
    """
    opaque_pixels = []
    for im in images:
        raw = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        for r, g, b, a in raw:
            if a >= 210:
                opaque_pixels.append((r, g, b))
    if not opaque_pixels:
        opaque_pixels = [(255, 92, 176)]
    side = max(16, int(math.ceil(math.sqrt(len(opaque_pixels)))))
    pad_n = side * side - len(opaque_pixels)
    sample = Image.new("RGB", (side, side))
    sample.putdata(opaque_pixels + [opaque_pixels[-1]] * pad_n)
    q = sample.quantize(colors=191, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    raw_pal = q.getpalette() or []
    pal: list[tuple[int, int, int, int]] = [(0, 0, 0, 0)]
    for i in range(191):
        r = raw_pal[i * 3] if i * 3 + 2 < len(raw_pal) else 0
        g = raw_pal[i * 3 + 1] if i * 3 + 2 < len(raw_pal) else 0
        b = raw_pal[i * 3 + 2] if i * 3 + 2 < len(raw_pal) else 0
        pal.append((r, g, b, 255))

    glow_cols = [
        (255, 92, 176),   # PINK
        (170, 110, 255),  # VIOLET
        (255, 186, 104),  # PEACH
        (255, 240, 250),  # CORE
        (214, 72, 196),   # MAGENTA
        (38, 12, 58),     # CONTOUR
        (255, 120, 200),  # SHIMMER_TOP
        (150, 90, 255),   # SHIMMER_BOT
    ]
    alpha_steps = (24, 48, 72, 100, 128, 156, 182, 206)
    for col in glow_cols:
        for a in alpha_steps:
            pal.append((col[0], col[1], col[2], a))
    assert len(pal) == 256
    return pal


def encode_rgba_rle(im: Image.Image, pal: list[tuple[int, int, int, int]]) -> bytes:
    """Quantize RGBA image to 256-entry RGBA palette and 2-byte RLE encode: [run-1, idx]."""
    opaque_pal = pal[1:192]
    glow_pal = pal[192:256]
    cache: dict[tuple[int, int, int, int], int] = {}

    raw = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
    indices = []
    for r, g, b, a in raw:
        if a < 14:
            indices.append(0)
            continue
        # Coarse cache key (quantize to 4-bit buckets for fast exact-looking lookup)
        key = (r >> 3, g >> 3, b >> 3, a >> 4)
        idx = cache.get(key)
        if idx is None:
            if a >= 210:
                best_i = 1
                best_d = 10**9
                for i, (pr, pg, pb, _) in enumerate(opaque_pal, 1):
                    d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
                    if d < best_d:
                        best_d = d
                        best_i = i
                idx = best_i
            else:
                best_i = 192
                best_d = 10**9
                for i, (pr, pg, pb, pa) in enumerate(glow_pal, 192):
                    # Weight alpha strongly so neon bloom stays silky smooth
                    d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2 + 4 * (a - pa) ** 2
                    if d < best_d:
                        best_d = d
                        best_i = i
                idx = best_i
            cache[key] = idx
        indices.append(idx)

    out = bytearray()
    i = 0
    n = len(indices)
    while i < n:
        c = indices[i]
        run = 1
        while i + run < n and indices[i + run] == c and run < 255:
            run += 1
        out.append(run - 1)
        out.append(c)
        i += run
    return bytes(out)


def encode_alpha2_rle(im_l: Image.Image) -> bytes:
    """2-bit alpha RLE for palm silhouettes (tiny ~8 KB!)."""
    raw = im_l.get_flattened_data() if hasattr(im_l, "get_flattened_data") else im_l.getdata()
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


def tight_square(im: Image.Image, fill_ratio: float = 0.86) -> Image.Image:
    im = im.convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    w, h = im.size
    side = int(round(max(w, h) / fill_ratio))
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(im, ((side - w) // 2, (side - h) // 2))
    return canvas


def generate_header(orig_assets: Path, assets_dir: Path, out_path: Path):
    sys.path.insert(0, str(assets_dir))
    import restyle

    orig = orig_assets.read_text(encoding="utf-8")

    os_icons = [
        restyle.restyle(tight_square(Image.open(assets_dir / "os_mac.png"), 0.88), OS_ICON_PX, palms=True, seed=11),
        restyle.restyle(tight_square(Image.open(assets_dir / "os_ubuntu.png"), 0.88), OS_ICON_PX, palms=True, seed=22),
        restyle.restyle(tight_square(Image.open(assets_dir / "os_android.png"), 0.88), OS_ICON_PX, palms=True, seed=33),
        restyle.restyle(tight_square(Image.open(assets_dir / "os_linux.png"), 0.88), OS_ICON_PX, palms=True, seed=44),
    ]
    ut_icons = [
        restyle.outline(Image.open(assets_dir / "func_reset.png"), UT_ICON_PX),
        restyle.outline(Image.open(assets_dir / "func_shutdown.png"), UT_ICON_PX),
        restyle.outline(Image.open(assets_dir / "tool_shell.png"), UT_ICON_PX),
        restyle.outline(Image.open(assets_dir / "func_firmware.png"), UT_ICON_PX),
    ]
    sel_big = make_selection_frame(SEL_BIG_PX, 44, 5)
    sel_sm = make_selection_frame(SEL_SM_PX, 22, 3)
    badge = make_top_badge(assets_dir / "Audiowide-Regular.ttf")

    all_rgba = [*os_icons, *ut_icons, sel_big, sel_sm, badge]
    pal = build_rgba_palette(all_rgba)

    blob = bytearray()
    os_offs = []
    for im in os_icons:
        os_offs.append(len(blob))
        blob.extend(encode_rgba_rle(im, pal))
    ut_offs = []
    for im in ut_icons:
        ut_offs.append(len(blob))
        blob.extend(encode_rgba_rle(im, pal))
    sel_big_off = len(blob)
    blob.extend(encode_rgba_rle(sel_big, pal))
    sel_sm_off = len(blob)
    blob.extend(encode_rgba_rle(sel_sm, pal))
    badge_off = len(blob)
    blob.extend(encode_rgba_rle(badge, pal))

    # Left & right Vice City framing palm silhouettes (stored in compact 2-bit RLE!)
    palm_l = encode_alpha2_rle(make_palm_silhouette(restyle, mirror=False))
    palm_r = encode_alpha2_rle(make_palm_silhouette(restyle, mirror=True))
    palm_blob = palm_l + palm_r
    palm_r_off = len(palm_l)

    pal_lines = []
    for i in range(0, 256, 4):
        row = ", ".join(f"{{0x{pal[j][0]:02X},0x{pal[j][1]:02X},0x{pal[j][2]:02X},0x{pal[j][3]:02X}}}" for j in range(i, i + 4))
        pal_lines.append("  " + row + ",")
    extra_tables = (
        "STATIC CONST UINT8 gNeonPal[256][4] = {\n" + "\n".join(pal_lines) + "\n};\n"
        f"STATIC CONST UINT8 gNeonPalmRle[{len(palm_blob)}] = {{\n{fmt_c_bytes(palm_blob)}\n}};\n"
    )

    out = orig
    out, n1 = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n1 == 1
    out, n2 = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n2 == 1

    extra_defs = (
        f"#define PICKER_RLE_RGBA8       1\n"
        f"#define NEON_SEL_BIG_PX        {SEL_BIG_PX}U\n"
        f"#define NEON_SEL_SM_PX         {SEL_SM_PX}U\n"
        f"#define NEON_SEL_BIG_OFF       {sel_big_off}U\n"
        f"#define NEON_SEL_SM_OFF        {sel_sm_off}U\n"
        f"#define NEON_BADGE_W           {BADGE_W}U\n"
        f"#define NEON_BADGE_H           {BADGE_H}U\n"
        f"#define NEON_BADGE_OFF         {badge_off}U\n"
        f"#define NEON_PALM_W            {PALM_W}U\n"
        f"#define NEON_PALM_H            {PALM_H}U\n"
        f"#define NEON_PALM_R_OFF        {palm_r_off}U\n"
        f"#define PickerUIconInstall     PickerUIconLang\n"
    )
    out, n_notice = re.subn(
        r"(#define PICKER_NOTICE_COUNT\s+\d+U)",
        r"\1\n" + extra_defs.rstrip("\n"),
        out,
        count=1,
    )
    assert n_notice == 1

    out, n3 = re.subn(
        r"STATIC CONST UINT32 gPickerOsIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerOsIconOff[4] = {{ {', '.join(f'{x}U' for x in os_offs)} }};",
        out,
    )
    assert n3 == 1
    out, n4 = re.subn(
        r"STATIC CONST UINT32 gPickerUtilIconOff\[\d*\]\s*=\s*\{[^}]*\};",
        f"STATIC CONST UINT32 gPickerUtilIconOff[4] = {{ {', '.join(f'{x}U' for x in ut_offs)} }};",
        out,
    )
    assert n4 == 1
    out, n5 = re.subn(
        r"STATIC CONST UINT8 gPickerIconRle\[\d*\]\s*=\s*\{[^}]*\};",
        extra_tables + f"STATIC CONST UINT8 gPickerIconRle[{len(blob)}] = {{\n{fmt_c_bytes(bytes(blob))}\n}};",
        out,
        flags=re.DOTALL,
    )
    assert n5 == 1

    out_path.write_text(out, encoding="utf-8", newline="\n")
    print(f"[OK] Generated neon PickerAssets.h -> {out_path} (RGBA RLE={len(blob)} B, Palms={len(palm_blob)} B)")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orig-assets", type=Path, required=True)
    parser.add_argument("--assets-dir", type=Path, default=here / "assets")
    parser.add_argument("--out", type=Path, default=here / "PickerAssets.h")
    args = parser.parse_args()
    generate_header(args.orig_assets, args.assets_dir, args.out)


if __name__ == "__main__":
    main()
