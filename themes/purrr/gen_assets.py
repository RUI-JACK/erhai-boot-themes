#!/usr/bin/env python3
"""Generate purrr-boot PickerAssets.h using FaeArtz/purrr-boot's line-art cats (3-bit 8-index palette RLE)."""
import argparse
import json
import math
from pathlib import Path
import re
import sys
from PIL import Image, ImageDraw, ImageFont

# Dimensions tuned for OnePlus Pad 2 Pro 3392x2400 (cleanly fits 420x420 OS cushion & 168x168 tool cushion)
OS_ICON_PX = 360
UT_ICON_PX = 124
CUSHION_BIG_PX = 420
CUSHION_SM_PX = 168
BADGE_W, BADGE_H = 320, 104
NAP_W, NAP_H = 880, 680

OS_GLYPHS = {
    "mac": 0xF179,
    "ubuntu": 0xF31B,
    "android": 0xF17B,
    "linux": 0xF31A,
}
SMALL_GLYPHS = {
    "reset": 0xF0709,
    "shutdown": 0xF0425,
    "fastboot": 0xF018D,
    "install": 0xF061A,
}


def hex_rgb(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def blend(fg, bg, alpha: float):
    return tuple(int(round(fg[i] * alpha + bg[i] * (1.0 - alpha))) for i in range(3))


def quantize_to_8idx(img_rgba: Image.Image, pal_rgb: dict) -> list[int]:
    """Quantize RGBA image rendered with purrr-boot colors into 8 semantic palette indices (0..7).
    0: transparent
    1: cat body fill (opaque bg color)
    2: ink (100%)
    3: ink_mid (65% ink over bg)
    4: ink_soft (30% ink over bg)
    5: soft (blanket, zzz, stitched seam)
    6: blush (rosy cheeks)
    7: cushion (cozy pillow fill)
    """
    bg = pal_rgb["bg"]
    ink = pal_rgb["ink"]
    soft = pal_rgb["soft"]
    blush = blend(pal_rgb["blush"], bg, 170 / 255.0)
    cushion = pal_rgb["cushion"]
    targets = [
        None,                       # 0: transparent
        bg,                         # 1: opaque bg (cat fill)
        ink,                        # 2: ink 100%
        blend(ink, bg, 0.65),       # 3: ink 65% AA
        blend(ink, bg, 0.30),       # 4: ink 30% AA
        soft,                       # 5: soft
        blush,                      # 6: blush
        cushion,                    # 7: cushion
    ]

    raw = img_rgba.get_flattened_data() if hasattr(img_rgba, "get_flattened_data") else img_rgba.getdata()
    out = []
    for r, g, b, a in raw:
        if a < 28:
            out.append(0)
            continue
        # Composite semi-transparent edge pixels over bg for classification
        if a < 240:
            af = a / 255.0
            cr = int(round(r * af + bg[0] * (1.0 - af)))
            cg = int(round(g * af + bg[1] * (1.0 - af)))
            cb = int(round(b * af + bg[2] * (1.0 - af)))
            # Semi-transparent ink edges should not snap to opaque bg fill (1); allow 0 (transparent)
            best_idx = 0
            best_d = (cr - bg[0]) ** 2 + (cg - bg[1]) ** 2 + (cb - bg[2]) ** 2
            for idx in range(2, 8):
                tr, tg, tb = targets[idx]
                d = (cr - tr) ** 2 + (cg - tg) ** 2 + (cb - tb) ** 2
                if d < best_d:
                    best_d = d
                    best_idx = idx
            out.append(best_idx)
        else:
            best_idx = 1
            best_d = (r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2
            for idx in range(2, 8):
                tr, tg, tb = targets[idx]
                d = (r - tr) ** 2 + (g - tg) ** 2 + (b - tb) ** 2
                if d < best_d:
                    best_d = d
                    best_idx = idx
            out.append(best_idx)
    return out


def rle_encode_pal3(indices: list[int]) -> bytes:
    """3-bit palette RLE: byte = ((run - 1) << 3) | (idx & 7), max run = 32."""
    out = bytearray()
    i = 0
    n = len(indices)
    while i < n:
        c = indices[i] & 7
        run = 1
        while i + run < n and indices[i + run] == c and run < 32:
            run += 1
        out.append(((run - 1) << 3) | c)
        i += run
    return bytes(out)


def fmt_c_bytes(data: bytes) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        lines.append("  " + ", ".join(f"0x{b:02X}" for b in chunk) + ",")
    return "\n".join(lines)


def build_purrr_art(assets_dir: Path, palette_name: str):
    sys.path.insert(0, str(assets_dir))
    import cats
    import ink as ink_mod

    pal_json = json.loads((assets_dir / f"{palette_name}.json").read_text(encoding="utf-8"))
    pal_rgb = {k: hex_rgb(pal_json[k]) for k in ("bg", "ink", "soft", "cushion", "accent", "blush")}
    rgba = lambda name, a=255: pal_rgb[name] + (a,)

    nunito_ttf = str(assets_dir / "Nunito.ttf")
    glyph_ttf = str(assets_dir / "purrr-glyphs.ttf")

    def nunito(size, weight="ExtraBold"):
        f = ImageFont.truetype(nunito_ttf, size)
        try:
            f.set_variation_by_name(weight)
        except Exception:
            pass
        return f

    def text_img(text, font, color, pad=4):
        tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        l, t, r, b = tmp.textbbox((0, 0), text, font=font)
        im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((pad - l, pad - t), text, font=font, fill=color)
        return im

    def draw_cat(cat, width, stroke, blush=True):
        vw, vh = cat["viewbox"]
        w, h = width, int(width * vh / vw)
        fills = cat["fill"] if isinstance(cat["fill"], list) else [cat["fill"]]
        lines = cat["lines"]
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for shape, outline in zip(fills, lines):
            out.alpha_composite(
                ink_mod.render([outline], cat["viewbox"], (w, h), rgba("ink"), stroke, fills=[(shape, rgba("bg"))])
            )
        if blush and cat.get("blush"):
            cheeks = Image.new("RGBA", (w * 4, h * 4), (0, 0, 0, 0))
            d = ImageDraw.Draw(cheeks)
            s = w * 4 / vw
            for bx, by in cat["blush"]:
                r = 5.5 * s
                d.ellipse([bx * s - r, by * s - r * 0.6, bx * s + r, by * s + r * 0.6], fill=rgba("blush", 170))
            out.alpha_composite(cheeks.resize((w, h), Image.Resampling.LANCZOS))
        rest = lines[len(fills) :]
        if rest:
            out.alpha_composite(ink_mod.render(rest, cat["viewbox"], (w, h), rgba("ink"), stroke))
        return out

    def glyph(size, cp, frac, color):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        f = ImageFont.truetype(glyph_ttf, int(size * frac))
        ch = chr(cp)
        l, t, r, b = d.textbbox((0, 0), ch, font=f)
        d.text(((size - (r - l)) / 2 - l, (size - (b - t)) / 2 - t), ch, font=f, fill=color)
        return im

    def tag(size, cp):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        lw = max(2, size // 14)
        d.ellipse([lw, lw, size - lw, size - lw], fill=rgba("bg"), outline=rgba("ink"), width=lw)
        im.alpha_composite(glyph(size, cp, 0.50, rgba("ink")))
        return im

    def make_os_kitty(size, pose, cp):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        stroke = max(4, int(round(size * 0.025)))
        if pose == "sitting":
            cat = draw_cat(cats.SITTING, int(size * 0.66), stroke)
            pos = (int(size * 0.14), size - cat.height - int(size * 0.10))
            tpos = (0.62, 0.30)
        elif pose == "stretching":
            cat = draw_cat(cats.STRETCHING, int(size * 0.92), stroke)
            pos = (int(size * 0.04), size - cat.height - int(size * 0.18))
            tpos = (0.40, 0.56)
        elif pose == "loaf":
            cat = draw_cat(cats.sleeping(awake=True), int(size * 0.84), stroke)
            pos = (int(size * 0.08), size - cat.height - int(size * 0.18))
            tpos = (0.62, 0.20)
        else:
            cat = draw_cat(cats.HEAD, int(size * 0.74), stroke)
            pos = ((size - cat.width) // 2, int(size * 0.04))
            tpos = (0.35, 0.62)
        im.alpha_composite(cat, pos)
        t = tag(int(size * 0.30), cp)
        im.alpha_composite(t, (int(size * tpos[0]), int(size * tpos[1])))
        return im

    def make_tool_kitty(size, cp):
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        frame = draw_cat(cats.HEAD_FRAME, int(size * 0.92), max(3, int(round(size * 0.052))), blush=False)
        im.alpha_composite(frame, ((size - frame.width) // 2, (size - frame.height) // 2))
        im.alpha_composite(glyph(size, cp, 0.36, rgba("ink")), (0, int(size * 0.08)))
        return im

    def make_cushion(size, radius):
        im = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        s = size * 4
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius * 4, fill=rgba("cushion"))
        inset, dash, gap = s * 0.07, s * 0.035, s * 0.03
        r = radius * 4 - inset
        x0, y0, x1, y1 = inset, inset, s - inset, s - inset
        perim = []
        for a in range(0, 360, 2):
            t = math.radians(a)
            qx = x1 - r if math.cos(t) >= 0 else x0 + r
            qy = y1 - r if math.sin(t) >= 0 else y0 + r
            perim.append((qx + r * math.cos(t), qy + r * math.sin(t)))
        perim.append(perim[0])
        fine = []
        for (ax, ay), (bx, by) in zip(perim, perim[1:]):
            n = max(1, int(math.hypot(bx - ax, by - ay) / (s * 0.005)))
            fine += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
        perim = fine + [perim[-1]]
        dist, on, acc, seam = 0.0, True, [], []
        for (ax, ay), (bx, by) in zip(perim, perim[1:]):
            seg = math.hypot(bx - ax, by - ay)
            acc.append((ax, ay))
            dist += seg
            if dist >= (dash if on else gap):
                if on and len(acc) > 1:
                    seam.append(acc + [(bx, by)])
                acc, dist, on = [], 0.0, not on
        for line in seam:
            d.line(line, fill=rgba("soft"), width=max(2, int(s * 0.012)), joint="curve")
        return im.resize((size, size), Image.Resampling.LANCZOS)

    def make_badge():
        im = Image.new("RGBA", (BADGE_W, BADGE_H), (0, 0, 0, 0))
        head = draw_cat(cats.HEAD_FRAME, 78, 7, blush=False)
        im.alpha_composite(head, (4, (BADGE_H - head.height) // 2))
        label = text_img("purrr", nunito(62), rgba("ink"))
        im.alpha_composite(label, (4 + head.width + 26, (BADGE_H - label.height) // 2 + 2))
        return im

    def make_napping_cat():
        im = Image.new("RGBA", (NAP_W, NAP_H), (0, 0, 0, 0))
        cw = 760
        cat = draw_cat(cats.sleeping(), cw, 12)
        cx = (NAP_W - cw) // 2
        cy = NAP_H - cat.height - 44
        bw, bh = int(cw * 1.08), 36
        n = int(bw / (bh * 0.9))
        paths = [f"M {i * bw / n + bh * 0.3:.1f} {bh * 0.9:.1f} L {i * bw / n + bh * 0.8:.1f} {bh * 0.15:.1f}" for i in range(n)]
        bl = ink_mod.render(paths, (bw, bh), (bw, bh), rgba("soft"), 5)
        im.alpha_composite(bl, (max(0, cx - 14), cy + cat.height - 22))
        im.alpha_composite(cat, (cx, cy))
        for dx, dy, sz in ((72, -52, 46), (144, -124, 62), (234, -216, 82)):
            z = text_img("z", nunito(sz), rgba("soft"))
            im.alpha_composite(z, (cx + dx, max(0, cy + dy)))
        return im

    os_icons = [
        make_os_kitty(OS_ICON_PX, "sitting", OS_GLYPHS["mac"]),        # macOS: sitting kitty + Apple tag
        make_os_kitty(OS_ICON_PX, "head", OS_GLYPHS["ubuntu"]),        # Linux/Ubuntu: cat head + Ubuntu tag
        make_os_kitty(OS_ICON_PX, "stretching", OS_GLYPHS["android"]), # Android: stretching kitty + Android tag
        make_os_kitty(OS_ICON_PX, "loaf", OS_GLYPHS["linux"]),         # Generic: cat loaf + Tux tag
    ]
    ut_icons = [
        make_tool_kitty(UT_ICON_PX, SMALL_GLYPHS["reset"]),
        make_tool_kitty(UT_ICON_PX, SMALL_GLYPHS["shutdown"]),
        make_tool_kitty(UT_ICON_PX, SMALL_GLYPHS["fastboot"]),
        make_tool_kitty(UT_ICON_PX, SMALL_GLYPHS["install"]),
    ]
    cushion_big = make_cushion(CUSHION_BIG_PX, 72)
    cushion_sm = make_cushion(CUSHION_SM_PX, 34)
    badge = make_badge()
    nap = make_napping_cat()
    return pal_rgb, os_icons, ut_icons, cushion_big, cushion_sm, badge, nap


def generate_header(orig_assets: Path, assets_dir: Path, out_path: Path, palette_name: str):
    orig = orig_assets.read_text(encoding="utf-8")
    pal_rgb, os_icons, ut_icons, cushion_big, cushion_sm, badge, nap = build_purrr_art(assets_dir, palette_name)

    blob = bytearray()
    os_offs = []
    for im in os_icons:
        os_offs.append(len(blob))
        blob.extend(rle_encode_pal3(quantize_to_8idx(im, pal_rgb)))
    ut_offs = []
    for im in ut_icons:
        ut_offs.append(len(blob))
        blob.extend(rle_encode_pal3(quantize_to_8idx(im, pal_rgb)))
    cush_big_off = len(blob)
    blob.extend(rle_encode_pal3(quantize_to_8idx(cushion_big, pal_rgb)))
    cush_sm_off = len(blob)
    blob.extend(rle_encode_pal3(quantize_to_8idx(cushion_sm, pal_rgb)))
    badge_off = len(blob)
    blob.extend(rle_encode_pal3(quantize_to_8idx(badge, pal_rgb)))
    nap_off = len(blob)
    blob.extend(rle_encode_pal3(quantize_to_8idx(nap, pal_rgb)))

    bg = pal_rgb["bg"]
    ink = pal_rgb["ink"]
    soft = pal_rgb["soft"]
    blush = blend(pal_rgb["blush"], bg, 170 / 255.0)
    cushion = pal_rgb["cushion"]
    accent = pal_rgb["accent"]
    ink_mid = blend(ink, bg, 0.65)
    ink_soft = blend(ink, bg, 0.30)

    def c_rgb(t):
        return f"0x{t[0]:02X}, 0x{t[1]:02X}, 0x{t[2]:02X}"

    out = orig
    out, n1 = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n1 == 1
    out, n2 = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n2 == 1

    extra_defs = (
        f"#define PICKER_RLE_PAL3        1\n"
        f"#define PURRR_CUSH_BIG_PX      {CUSHION_BIG_PX}U\n"
        f"#define PURRR_CUSH_SM_PX       {CUSHION_SM_PX}U\n"
        f"#define PURRR_CUSH_BIG_OFF     {cush_big_off}U\n"
        f"#define PURRR_CUSH_SM_OFF      {cush_sm_off}U\n"
        f"#define PURRR_BADGE_W          {BADGE_W}U\n"
        f"#define PURRR_BADGE_H          {BADGE_H}U\n"
        f"#define PURRR_BADGE_OFF        {badge_off}U\n"
        f"#define PURRR_NAP_W            {NAP_W}U\n"
        f"#define PURRR_NAP_H            {NAP_H}U\n"
        f"#define PURRR_NAP_OFF          {nap_off}U\n"
        f"#define PURRR_RGB_BG           {c_rgb(bg)}\n"
        f"#define PURRR_RGB_INK          {c_rgb(ink)}\n"
        f"#define PURRR_RGB_INK_MID      {c_rgb(ink_mid)}\n"
        f"#define PURRR_RGB_INK_SOFT     {c_rgb(ink_soft)}\n"
        f"#define PURRR_RGB_SOFT         {c_rgb(soft)}\n"
        f"#define PURRR_RGB_BLUSH        {c_rgb(blush)}\n"
        f"#define PURRR_RGB_CUSHION      {c_rgb(cushion)}\n"
        f"#define PURRR_RGB_ACCENT       {c_rgb(accent)}\n"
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
        f"STATIC CONST UINT8 gPickerIconRle[{len(blob)}] = {{\n{fmt_c_bytes(bytes(blob))}\n}};",
        out,
        flags=re.DOTALL,
    )
    assert n5 == 1

    out_path.write_text(out, encoding="utf-8", newline="\n")
    print(f"[OK] Generated purrr ({palette_name}) PickerAssets.h -> {out_path} (total RLE blob = {len(blob)} bytes)")


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orig-assets", type=Path, required=True)
    parser.add_argument("--assets-dir", type=Path, default=here / "assets")
    parser.add_argument("--out", type=Path, default=here / "PickerAssets.h")
    parser.add_argument("--palette", default="cream", choices=("cream", "night", "oled", "purrr"))
    args = parser.parse_args()
    generate_header(args.orig_assets, args.assets_dir, args.out, args.palette)


if __name__ == "__main__":
    main()
