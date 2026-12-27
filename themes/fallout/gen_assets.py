#!/usr/bin/env python3
"""Generate Fallout RobCo CRT PickerAssets.h (phosphor icons, RobCo header, Vault Boy mascot) as 2-bit RLE."""
import argparse
from pathlib import Path
import re
from statistics import median
from PIL import Image

OS_ICON_PX = 384
UT_ICON_PX = 112
HEADER_W, HEADER_H = 1480, 192
MASCOT_W, MASCOT_H = 740, 784


def extract_grub_art_alpha(bg_path: Path, bounds: tuple[int, int, int, int]) -> Image.Image:
    """Extract glowing foreground alpha matte from grub-background.png (exact AlexFyod algorithm)."""
    im = Image.open(bg_path).convert("RGB")
    w, h = im.size
    if (w, h) != (1920, 1080):
        raise ValueError(f"Expected 1920x1080 grub-background.png, got {w}x{h}")
    raw = im.tobytes()
    left, top, right, bottom = bounds
    out = bytearray()
    for row in range(top, bottom):
        row_start = row * w * 3
        reds = raw[row_start + left * 3 : row_start + right * 3 : 3]
        floor = median(raw[row_start + x * 3] for x in (260, 360, 483, 1350))
        bright = sorted(v for v in reds if v > 70)
        fg = max(96, bright[9 * len(bright) // 10] if bright else 105)
        for red in reds:
            alpha = (red - floor) / (fg - floor)
            out.append(round(255 * max(0.0, min(1.0, (alpha - 0.10) / 0.87))))
    return Image.frombytes("L", (right - left, bottom - top), bytes(out))


def load_icon_alpha(png_path: Path, size: int, pad_ratio: float = 1.0) -> Image.Image:
    """Load Fallout phosphor icon alpha channel (preserving crisp anti-aliased silhouettes & reticles)."""
    im = Image.open(png_path).convert("RGBA")
    if pad_ratio < 0.999:
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        w, h = im.size
        m = max(w, h)
        side = int(round(m / pad_ratio))
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(im, ((side - w) // 2, (side - h) // 2))
        im = canvas
    if im.size != (size, size):
        im = im.resize((size, size), Image.Resampling.LANCZOS)
    return im.split()[3]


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

    # 4 OS icons (384x384 from fallout-refind-theme icons/384-144/)
    os_icons = [
        load_icon_alpha(assets_dir / "os_macos.png", OS_ICON_PX),
        load_icon_alpha(assets_dir / "os_ubuntu.png", OS_ICON_PX),
        load_icon_alpha(assets_dir / "os_android.png", OS_ICON_PX),
        load_icon_alpha(assets_dir / "os_linux.png", OS_ICON_PX),
    ]
    # 4 Utility icons (112x112 from fallout-refind-theme icons/384-144/)
    ut_icons = [
        load_icon_alpha(assets_dir / "func_reset.png", UT_ICON_PX, pad_ratio=0.80),
        load_icon_alpha(assets_dir / "func_shutdown.png", UT_ICON_PX, pad_ratio=0.80),
        load_icon_alpha(assets_dir / "tool_shell.png", UT_ICON_PX, pad_ratio=0.78),
        load_icon_alpha(assets_dir / "func_firmware.png", UT_ICON_PX, pad_ratio=0.80),
    ]
    # RobCo top header & Vault Boy mascot extracted straight from grub-background.png
    bg_png = assets_dir / "grub-background.png"
    header_art = extract_grub_art_alpha(bg_png, (579, 43, 1288, 135)).resize(
        (HEADER_W, HEADER_H), Image.Resampling.LANCZOS
    )
    mascot_art = extract_grub_art_alpha(bg_png, (1400, 535, 1871, 1034)).resize(
        (MASCOT_W, MASCOT_H), Image.Resampling.LANCZOS
    )

    blob = bytearray()
    os_offs = []
    for im in os_icons:
        os_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    ut_offs = []
    for im in ut_icons:
        ut_offs.append(len(blob))
        blob.extend(rle_encode_alpha2(im))
    header_off = len(blob)
    blob.extend(rle_encode_alpha2(header_art))
    mascot_off = len(blob)
    blob.extend(rle_encode_alpha2(mascot_art))

    out = orig
    out, n1 = re.subn(r"#define PICKER_OS_ICON_PX\s+\d+U", f"#define PICKER_OS_ICON_PX  {OS_ICON_PX}U", out)
    assert n1 == 1
    out, n2 = re.subn(r"#define PICKER_UT_ICON_PX\s+\d+U", f"#define PICKER_UT_ICON_PX  {UT_ICON_PX}U", out)
    assert n2 == 1

    extra_defs = (
        f"#define FALLOUT_HEADER_W   {HEADER_W}U\n"
        f"#define FALLOUT_HEADER_H   {HEADER_H}U\n"
        f"#define FALLOUT_HEADER_OFF {header_off}U\n"
        f"#define FALLOUT_MASCOT_W   {MASCOT_W}U\n"
        f"#define FALLOUT_MASCOT_H   {MASCOT_H}U\n"
        f"#define FALLOUT_MASCOT_OFF {mascot_off}U\n"
        f"#define PickerUIconInstall PickerUIconLang\n"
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
    print(f"[OK] Generated Fallout PickerAssets.h -> {out_path} (total RLE blob = {len(blob)} bytes)")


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
