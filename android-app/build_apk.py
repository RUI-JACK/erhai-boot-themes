#!/usr/bin/env python3
"""Compile & sign Erhai Boot Themes APK natively using Android SDK build-tools (no Gradle needed)."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
SDK = Path(r"D:\codex\tools\android-sdk")
BUILD_TOOLS = SDK / "build-tools/35.0.0"
ANDROID_JAR = SDK / "platforms/android-35/android.jar"
KEYSTORE = Path(r"D:\OnePlusPad2Pro_macOS_Install\erhai_boot_themes_release.jks")
OUT_APK = REPO_ROOT / "releases/app-v1.3.0/ErhaiBootThemes-v1.3.0.apk"
PC_COPY_APK = Path(r"D:\OnePlusPad2Pro_macOS_Install\ErhaiBootThemes-v1.3.0.apk")
ORIG_EFI = Path(r"D:\OnePlusPad2Pro_macOS_Install\UniXNU.orig.efi")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def make_launcher_icon(dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    S = 576
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Dark obsidian squircle icon with minimal dual-boot split glyph
    d.rounded_rectangle([24, 24, S - 24, S - 24], radius=128, fill=(14, 16, 22, 255), outline=(45, 54, 72, 255), width=8)
    # Tablet outline
    d.rounded_rectangle([118, 164, S - 118, S - 164], radius=34, fill=(22, 26, 36, 255), outline=(235, 240, 248, 255), width=14)
    # Two clean icon dots + Segue selection pill inside tablet
    d.ellipse([186, 238, 254, 306], fill=(224, 230, 240, 255))
    d.ellipse([S - 254, 238, S - 186, 306], fill=(77, 163, 255, 255))
    d.rounded_rectangle([S - 252, 336, S - 188, 352], radius=8, fill=(77, 163, 255, 255))
    im.resize((192, 192), Image.Resampling.LANCZOS).save(dst)


def prepare_assets():
    assets = APP_DIR / "assets"
    efi_dir = assets / "efi"
    prev_dir = assets / "previews"
    efi_dir.mkdir(parents=True, exist_ok=True)
    prev_dir.mkdir(parents=True, exist_ok=True)

    catalog_spec = [
        ("segue", "Segue 纯黑无字", "极简纯黑画布 · 高分纯白图标与圆角横杠", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-segue/UniXNU_segue.efi", REPO_ROOT / "themes/segue/preview.png"),
        ("fallout", "Fallout 辐射 CRT", "RobCo 绿屏扫描线 · 避难所小子与磷光绿准星", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-fallout/UniXNU_fallout.efi", REPO_ROOT / "themes/fallout/preview.png"),
        ("purrr", "purrr 奶油小猫", "手绘纸底色 · 坐姿苹果猫、伸懒腰安卓猫与打盹猫", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-purrr/UniXNU_purrr.efi", REPO_ROOT / "themes/purrr/preview.png"),
        ("neon", "Neon 迈阿密落日", "Vice City 合成波 · 棕榈落日图标、条纹太阳与霓虹网格", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-neon/UniXNU_neon.efi", REPO_ROOT / "themes/neon/preview.png"),
        ("minimal", "Minimal 柔雾极简", "rEFInd-minimal 原版柔雾渐变壁纸 · 无字炭黑图标与小三角选中态", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-minimal/UniXNU_minimal.efi", REPO_ROOT / "themes/minimal/preview.png"),
        ("calm", "Calm 雪山暮色", "rEFInd-calm 虚化雪山暮色壁纸 · 纯白高分图标与横杠 / 小三角选中态", "v0.17.0", "builtin",
         REPO_ROOT / "releases/v0.17.0-calm/UniXNU_calm.efi", REPO_ROOT / "themes/calm/preview.png"),
    ]
    if ORIG_EFI.is_file():
        catalog_spec.append(
            ("stock", "原厂官方原版", "官方 v0.17.0 默认启动菜单（一键还原）", "v0.17.0", "stock", ORIG_EFI, None)
        )

    entries = []
    for tid, name, sub, ver, stype, src_efi, src_prev in catalog_spec:
        dst_efi = efi_dir / f"UniXNU_{tid}.efi"
        shutil.copyfile(src_efi, dst_efi)
        prev_rel = ""
        if src_prev and src_prev.is_file():
            dst_prev = prev_dir / f"{tid}.png"
            # Resize preview to clean 848x600 JPEG/PNG to keep APK snappy & compact
            Image.open(src_prev).resize((848, 600), Image.Resampling.LANCZOS).save(dst_prev, optimize=True)
            prev_rel = f"previews/{tid}.png"
        entries.append({
            "id": tid,
            "name": name,
            "subtitle": sub,
            "version": ver,
            "sourceType": stype,
            "efi": f"efi/UniXNU_{tid}.efi",
            "preview": prev_rel,
            "sha256": sha256_file(dst_efi),
        })

    (assets / "themes.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"[1/5] Prepared {len(entries)} built-in themes in {assets}")


def ensure_keystore():
    if KEYSTORE.is_file():
        return
    subprocess.run([
        "keytool", "-genkeypair", "-v",
        "-keystore", str(KEYSTORE),
        "-alias", "erhaiboot",
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
        "-storepass", "erhaiboot2026", "-keypass", "erhaiboot2026",
        "-dname", "CN=ErhaiBootThemes, OU=Personal, O=Ray, L=Local, C=CN",
    ], check=True)
    print(f"      Created persistent signing keystore at {KEYSTORE}")


def build():
    make_launcher_icon(APP_DIR / "res/mipmap-xxhdpi/ic_launcher.png")
    prepare_assets()
    ensure_keystore()

    build_dir = REPO_ROOT / "work/android_build"
    gen_dir = build_dir / "gen"
    obj_dir = build_dir / "classes"
    dex_dir = build_dir / "dex"
    flat_dir = build_dir / "res_flat"
    for d in (gen_dir, obj_dir, dex_dir, flat_dir):
        d.mkdir(parents=True, exist_ok=True)

    aapt2 = str(BUILD_TOOLS / "aapt2.exe")
    d8 = str(BUILD_TOOLS / "d8.bat")
    zipalign = str(BUILD_TOOLS / "zipalign.exe")
    apksigner = str(BUILD_TOOLS / "apksigner.bat")

    print("[2/5] Compiling resources & linking base APK with aapt2 ...")
    flat_zip = flat_dir / "res.zip"
    subprocess.run([aapt2, "compile", "--dir", str(APP_DIR / "res"), "-o", str(flat_zip)], check=True)

    unaligned = build_dir / "app-unaligned.apk"
    subprocess.run([
        aapt2, "link",
        "-I", str(ANDROID_JAR),
        "--manifest", str(APP_DIR / "AndroidManifest.xml"),
        "--java", str(gen_dir),
        "-A", str(APP_DIR / "assets"),
        "-o", str(unaligned),
        str(flat_zip),
    ], check=True)

    print("[3/5] Compiling Java 17 sources with javac ...")
    java_files = [str(p) for p in (APP_DIR / "src").rglob("*.java")] + [str(p) for p in gen_dir.rglob("*.java")]
    subprocess.run([
        "javac", "--release", "17", "-encoding", "UTF-8",
        "-Xlint:all", "-Xlint:-deprecation", "-Werror",
        "-cp", str(ANDROID_JAR),
        "-d", str(obj_dir),
        *java_files,
    ], check=True)

    print("[4/5] Converting bytecode to DEX with d8 & packaging APK ...")
    class_files = [str(p) for p in obj_dir.rglob("*.class")]
    subprocess.run([
        d8, "--release", "--min-api", "31",
        "--lib", str(ANDROID_JAR),
        "--output", str(dex_dir),
        *class_files,
    ], check=True)

    # Inject classes.dex into unaligned APK zip cleanly using Python zipfile
    import zipfile
    packed = build_dir / "app-packed.apk"
    with zipfile.ZipFile(unaligned, "r") as zin, zipfile.ZipFile(packed, "w") as zout:
        for item in zin.infolist():
            if item.filename == "classes.dex":
                continue
            zout.writestr(item, zin.read(item.filename))
        zout.write(dex_dir / "classes.dex", "classes.dex", compress_type=zipfile.ZIP_DEFLATED)

    aligned = build_dir / "app-aligned.apk"
    subprocess.run([zipalign, "-f", "-p", "4", str(packed), str(aligned)], check=True)

    print("[5/5] Signing & verifying APK v2/v3 signature ...")
    OUT_APK.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        apksigner, "sign",
        "--ks", str(KEYSTORE),
        "--ks-key-alias", "erhaiboot",
        "--ks-pass", "pass:erhaiboot2026",
        "--key-pass", "pass:erhaiboot2026",
        "--out", str(OUT_APK),
        str(aligned),
    ], check=True)
    subprocess.run([apksigner, "verify", "--verbose", str(OUT_APK)], check=True)

    shutil.copyfile(OUT_APK, PC_COPY_APK)
    apk_sha = sha256_file(OUT_APK)
    (OUT_APK.parent / "SHA256SUMS.txt").write_text(
        f"{apk_sha}  {OUT_APK.name}\n", encoding="utf-8", newline="\n"
    )
    print(f"\nSUCCESS! Built & signed APK:")
    print(f"  Path   : {OUT_APK} ({OUT_APK.stat().st_size:,} bytes)")
    print(f"  PC Copy: {PC_COPY_APK}")
    print(f"  SHA-256: {apk_sha}")


if __name__ == "__main__":
    build()
