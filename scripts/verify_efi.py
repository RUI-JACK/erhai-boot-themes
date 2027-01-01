#!/usr/bin/env python3
"""Verify compiled UniXNU_*.efi: PE32+ ARM64, NT36536 touch fw, DarwinLoader, Gunyah 32s watchdog, C RLE/hit-test."""
import argparse
import importlib.util
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile


def find_gcc() -> str:
    return (
        shutil.which("gcc")
        or (
            r"C:\Users\RAY\AppData\Local\Microsoft\WinGet\Packages"
            r"\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin\gcc.exe"
            if platform.system() == "Windows"
            else ""
        )
    )


def check_pe(efi_path: Path, staged: Path, upstream: Path):
    data = efi_path.read_bytes()
    assert data[:2] == b"MZ", "Missing MZ header"
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe_off:pe_off + 4] == b"PE\x00\x00", "Missing PE signature"
    machine, num_sec, _ts, _sym, _nsym, opt_sz, _chars = struct.unpack_from("<HHIIIHH", data, pe_off + 4)
    opt_off = pe_off + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    entry_rva = struct.unpack_from("<I", data, opt_off + 16)[0]
    subsystem = struct.unpack_from("<H", data, opt_off + 68)[0]

    assert machine == 0xAA64, f"Expected ARM64 0xAA64, got {machine:#x}"
    assert magic == 0x20B, f"Expected PE32+ 0x20B, got {magic:#x}"
    assert subsystem == 10, f"Expected EFI_APPLICATION (10), got {subsystem}"
    assert entry_rva != 0, "EntryPoint RVA is 0"

    touch_fw = upstream / "firmware/vendor/erhai/novatek/nt36536-xn242.bin"
    if touch_fw.is_file():
        fw_bytes = touch_fw.read_bytes()
        assert fw_bytes in data, "NT36536 touch firmware not embedded in UniXNU.efi!"

    for m in (b"Darwin", b"BOOT.BIN", b"UniXNU", b"picker", b"macos_nvram", b"menu: touch"):
        assert (m in data) or (m.decode().encode("utf-16le") in data), f"Missing binary marker {m!r}"

    map_path = staged / "Build/erhaiPkg/DEBUG_CLANGPDB/AARCH64/UniXNUPkg/Application/UniXNU/UniXNU/OUTPUT/UniXNU.map"
    if map_path.is_file():
        map_text = map_path.read_text(encoding="utf-8", errors="replace")
        for sym in ("DarwinCurrentEl", "DarwinEnter", "ErhaiMenuWatchdogKick"):
            assert sym in map_text, f"Missing symbol {sym} in UniXNU.map"
        assert ("ErhaiTouchStart" in map_text) or ("ErhaiEnsureTouchReady" in map_text), (
            "Missing touch entry symbol (ErhaiTouchStart / ErhaiEnsureTouchReady) in UniXNU.map"
        )

    print(f"[PASS 1/3] PE32+ ARM64 EFI_APPLICATION verified ({len(data)} B, Entry={entry_rva:#x}, DarwinLoader + NT36536 OK)")


def check_watchdog(staged: Path, upstream: Path):
    test_py = upstream / "firmware/boot-manager/tests/test_menu_watchdog.py"
    spec = importlib.util.spec_from_file_location("test_menu_watchdog", str(test_py))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ulib = staged / "package/UniXNUPkg/Library/UniXNULib"
    files = [ulib / f for f in ("Menu.c", "Boot.c", "Main.c", "Ui.c", "UiPicker.c", "ErhaiBootBridge.c", "ErhaiTouch.c")]
    lines = []
    for f in files:
        lines.extend(mod.source_lines(f))
    v = mod.violations(lines)
    assert v == [], f"Gunyah watchdog violations: {v}"
    print(f"[PASS 2/3] Gunyah 32s watchdog audit passed across {len(files)} C files (0 violations)")


def check_c_rle(inc_dir: Path):
    gcc = find_gcc()
    if not gcc or not Path(gcc).is_file():
        print("[SKIP 3/3] gcc not found; skipping C RLE/hitbox unit test")
        return

    code = r'''
#include <stdio.h>
#include <stdint.h>
#include <assert.h>
typedef uint8_t  UINT8;
typedef int8_t   INT8;
typedef uint16_t UINT16;
typedef uint32_t UINT32;
typedef unsigned short CHAR16;
#define STATIC static
#define CONST  const
#include "PickerLogic.h"
#include "PickerAssets.h"

static void check_rle(int w, int h, const uint8_t *rle, size_t cap) {
    size_t total = (size_t)w * (size_t)h, i = 0, lit = 0;
    const uint8_t *p = rle, *end = rle + cap;
    while (i < total) {
        assert(p < end);
#ifdef PICKER_RLE_RGBA8
        assert(p + 1 < end);
        size_t n = (size_t)(*p++) + 1U;
        uint8_t idx = *p++;
        if (idx > 0) lit += n;
#elif defined(PICKER_RLE_PAL3)
        uint8_t b = *p++;
        size_t n = (size_t)(b >> 3) + 1U;
        if ((b & 7U) > 0) lit += n;
#else
        uint8_t b = *p++;
        size_t n = (size_t)(b >> 2) + 1U;
        if ((b & 3U) > 0) lit += n;
#endif
        i += n;
    }
    assert(i == total && lit > 0);
}

#ifdef NEON_PALM_R_OFF
static void check_palm_rle(int w, int h, const uint8_t *rle, size_t cap) {
    size_t total = (size_t)w * (size_t)h, i = 0, lit = 0;
    const uint8_t *p = rle, *end = rle + cap;
    while (i < total) {
        assert(p < end);
        uint8_t b = *p++;
        size_t n = (size_t)(b >> 2) + 1U;
        if ((b & 3U) > 0) lit += n;
        i += n;
    }
    assert(i == total && lit > 0);
}
#endif

int main(void) {
    struct picker_layout lay;
    pkr_u32 util_mask = (1U << 2) | (1U << 3) | (1U << 4) | (1U << 5);
    assert(picker_compute_layout(3392, 2400, 6, util_mask, &lay) == 1);
    assert(lay.count == 6 && lay.os_count == 2);
    for (pkr_u32 i = 0; i < lay.count; ++i) {
        struct picker_slot a = lay.slots[i];
        assert(a.x + a.w <= 3392 && a.y + a.h <= 2400);
        for (pkr_u32 j = i + 1; j < lay.count; ++j) {
            struct picker_slot b = lay.slots[j];
            assert((a.x + a.w <= b.x) || (b.x + b.w <= a.x) || (a.y + a.h <= b.y) || (b.y + b.h <= a.y));
        }
        assert(picker_hit_test(&lay, a.x + a.w / 2, a.y + a.h / 2) == (int)i);
    }
    assert(picker_resolve_tap(1, 0, 6) == PICKER_TAP_SELECT);
    assert(picker_resolve_tap(1, 1, 6) == PICKER_TAP_ACTIVATE);
    size_t sz = sizeof(gPickerIconRle);
    for (int i = 0; i < 4; ++i) {
        check_rle(PICKER_OS_ICON_PX, PICKER_OS_ICON_PX, &gPickerIconRle[gPickerOsIconOff[i]], sz - gPickerOsIconOff[i]);
        check_rle(PICKER_UT_ICON_PX, PICKER_UT_ICON_PX, &gPickerIconRle[gPickerUtilIconOff[i]], sz - gPickerUtilIconOff[i]);
    }
#ifdef SEGUE_PILL_BIG_OFF
    check_rle(SEGUE_PILL_BIG_W, SEGUE_PILL_BIG_H, &gPickerIconRle[SEGUE_PILL_BIG_OFF], sz - SEGUE_PILL_BIG_OFF);
    check_rle(SEGUE_PILL_SM_W, SEGUE_PILL_SM_H, &gPickerIconRle[SEGUE_PILL_SM_OFF], sz - SEGUE_PILL_SM_OFF);
#endif
#ifdef FALLOUT_HEADER_OFF
    check_rle(FALLOUT_HEADER_W, FALLOUT_HEADER_H, &gPickerIconRle[FALLOUT_HEADER_OFF], sz - FALLOUT_HEADER_OFF);
    check_rle(FALLOUT_MASCOT_W, FALLOUT_MASCOT_H, &gPickerIconRle[FALLOUT_MASCOT_OFF], sz - FALLOUT_MASCOT_OFF);
#endif
#ifdef PURRR_NAP_OFF
    check_rle(PURRR_CUSH_BIG_PX, PURRR_CUSH_BIG_PX, &gPickerIconRle[PURRR_CUSH_BIG_OFF], sz - PURRR_CUSH_BIG_OFF);
    check_rle(PURRR_CUSH_SM_PX, PURRR_CUSH_SM_PX, &gPickerIconRle[PURRR_CUSH_SM_OFF], sz - PURRR_CUSH_SM_OFF);
    check_rle(PURRR_BADGE_W, PURRR_BADGE_H, &gPickerIconRle[PURRR_BADGE_OFF], sz - PURRR_BADGE_OFF);
    check_rle(PURRR_NAP_W, PURRR_NAP_H, &gPickerIconRle[PURRR_NAP_OFF], sz - PURRR_NAP_OFF);
#endif
#ifdef NEON_BADGE_OFF
    check_rle(NEON_SEL_BIG_PX, NEON_SEL_BIG_PX, &gPickerIconRle[NEON_SEL_BIG_OFF], sz - NEON_SEL_BIG_OFF);
    check_rle(NEON_SEL_SM_PX, NEON_SEL_SM_PX, &gPickerIconRle[NEON_SEL_SM_OFF], sz - NEON_SEL_SM_OFF);
    check_rle(NEON_BADGE_W, NEON_BADGE_H, &gPickerIconRle[NEON_BADGE_OFF], sz - NEON_BADGE_OFF);
    check_palm_rle(NEON_PALM_W, NEON_PALM_H, &gNeonPalmRle[0], sizeof(gNeonPalmRle));
    check_palm_rle(NEON_PALM_W, NEON_PALM_H, &gNeonPalmRle[NEON_PALM_R_OFF], sizeof(gNeonPalmRle) - NEON_PALM_R_OFF);
#endif
#ifdef MINIMAL_TRI_BIG_OFF
    check_rle(MINIMAL_TRI_BIG_W, MINIMAL_TRI_BIG_H, &gPickerIconRle[MINIMAL_TRI_BIG_OFF], sz - MINIMAL_TRI_BIG_OFF);
    assert(sizeof(gMinimalBgGrid) == (size_t)MINIMAL_BG_GRID_W * (size_t)MINIMAL_BG_GRID_H * 3U);
#endif
#ifdef CALM_BAR_BIG_OFF
    check_rle(CALM_BAR_BIG_W, CALM_BAR_BIG_H, &gPickerIconRle[CALM_BAR_BIG_OFF], sz - CALM_BAR_BIG_OFF);
    check_rle(CALM_TRI_SM_W, CALM_TRI_SM_H, &gPickerIconRle[CALM_TRI_SM_OFF], sz - CALM_TRI_SM_OFF);
    assert(sizeof(gCalmBgGrid) == (size_t)CALM_BG_GRID_W * (size_t)CALM_BG_GRID_H * 3U);
#endif
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        cfile = tdp / "test_picker.c"
        exe = tdp / ("test_picker.exe" if platform.system() == "Windows" else "test_picker")
        cfile.write_text(code, encoding="utf-8")
        subprocess.run([gcc, "-O2", "-Wall", "-Werror", f"-I{inc_dir}", str(cfile), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
    print("[PASS 3/3] C layout/hitbox + RLE bounds unit test passed (0 warnings, 0 OOB)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--efi", type=Path, required=True)
    parser.add_argument("--staged", type=Path, required=True)
    parser.add_argument("--upstream", type=Path, required=True)
    args = parser.parse_args()
    check_pe(args.efi, args.staged, args.upstream)
    check_watchdog(args.staged, args.upstream)
    check_c_rle(args.staged / "package/UniXNUPkg/Library/UniXNULib")


if __name__ == "__main__":
    main()
