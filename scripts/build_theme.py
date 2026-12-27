#!/usr/bin/env python3
"""Sync upstream yzddmr6/onepluspad-2pro-macos at any tag/commit, overlay a theme, compile & verify UniXNU.efi."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib

REPO_ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_URL = "https://github.com/yzddmr6/onepluspad-2pro-macos.git"


def find_exe(name: str, extra_candidates=()) -> str:
    found = shutil.which(name)
    if found:
        return found
    for c in extra_candidates:
        p = Path(c)
        if p.is_file():
            return str(p)
    sys.exit(f"Required executable not found: {name}")


def find_toolchain():
    is_win = platform.system() == "Windows"
    git = find_exe("git", [r"C:\Program Files\Git\cmd\git.exe", r"C:\Users\RAY\AppData\Local\hermes\git\cmd\git.exe"])
    patch = find_exe("patch", [r"C:\Program Files\Git\usr\bin\patch.exe", r"C:\Users\RAY\AppData\Local\hermes\git\usr\bin\patch.exe"])
    clang = find_exe("clang", [r"C:\Program Files\LLVM\bin\clang.exe"])
    gcc = find_exe(
        "gcc",
        [
            r"C:\Users\RAY\AppData\Local\Microsoft\WinGet\Packages\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin\gcc.exe"
        ],
    )
    make = (
        find_exe(
            "mingw32-make",
            [
                r"C:\Users\RAY\AppData\Local\Microsoft\WinGet\Packages\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin\mingw32-make.exe"
            ],
        )
        if is_win
        else find_exe("make")
    )
    return {
        "is_win": is_win,
        "git": git,
        "patch": patch,
        "clang_dir": str(Path(clang).resolve().parent),
        "gcc": gcc,
        "gcc_dir": str(Path(gcc).resolve().parent),
        "make": make,
    }


def ensure_git_commit(git: str, repo_dir: Path, url: str, ref: str):
    if not (repo_dir / ".git").exists():
        repo_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run([git, "-C", str(repo_dir), "init", "-q"], check=True)
        subprocess.run([git, "-C", str(repo_dir), "remote", "add", "origin", url], check=True)
    is_sha = bool(re.fullmatch(r"[0-9a-fA-F]{40}", ref))
    has_commit = is_sha and (
        subprocess.run([git, "-C", str(repo_dir), "cat-file", "-e", ref + "^{commit}"],
                       stderr=subprocess.DEVNULL).returncode == 0
    )
    if not has_commit:
        print(f"      Fetching {repo_dir.name} @ {ref} ...")
        subprocess.run([git, "-C", str(repo_dir), "fetch", "-q", "--depth=1", "origin", ref], check=True)
        if not is_sha:
            subprocess.run([git, "-C", str(repo_dir), "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)


def extract_archive(git: str, repo_dir: Path, ref: str, dest: Path, tmp_root: Path, *paths: str):
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [
        git, "-c", "core.autocrlf=false", "-c", "core.eol=lf",
        "-C", str(repo_dir), "archive", "--format=tar", ref, *paths,
    ]
    with tempfile.TemporaryFile(dir=tmp_root) as archive:
        subprocess.run(cmd, stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:") as tar:
            tar.extractall(dest, filter="data")


def git_blob(git: str, repo_dir: Path, rel_path: str) -> bytes:
    return subprocess.check_output([git, "-C", str(repo_dir), "show", f"HEAD:{rel_path}"])


def apply_patch(patch_exe: str, cwd: Path, patch_bytes: bytes, extra_args=()):
    cmd = [patch_exe, "--batch", "--forward", "--binary", "-s", "-p1", *extra_args]
    res = subprocess.run(cmd, cwd=str(cwd), input=patch_bytes, capture_output=True)
    if res.returncode != 0:
        sys.stderr.write(res.stdout.decode(errors="replace"))
        sys.stderr.write(res.stderr.decode(errors="replace"))
        raise RuntimeError(f"patch failed in {cwd}")


def build_basetools(staged: Path, tc: dict) -> Path:
    src_c = staged / "Mu_Basecore/BaseTools/Source/C"
    ext = ".exe" if tc["is_win"] else ""
    genfw = src_c / "bin" / f"GenFw{ext}"
    gensec = src_c / "bin" / f"GenSec{ext}"
    genffs = src_c / "bin" / f"GenFfs{ext}"
    if genfw.is_file() and gensec.is_file() and genffs.is_file():
        return genfw

    common_files = [
        "BasePeCoff.c", "BinderFuncs.c", "CommonLib.c", "Crc32.c",
        "Decompress.c", "EfiCompress.c", "EfiUtilityMsgs.c",
        "FirmwareVolumeBuffer.c", "FvLib.c", "MemoryFile.c", "MyAlloc.c",
        "OsPath.c", "ParseGuidedSectionTools.c", "ParseInf.c",
        "PeCoffLoaderEx.c", "SimpleFileParsing.c", "StringFuncs.c",
        "TianoCompress.c",
    ]
    inc_flags = [
        f"-I{src_c}", f"-I{src_c / 'Include/Common'}", f"-I{src_c / 'Include'}",
        f"-I{src_c / 'Include/IndustryStandard'}", f"-I{src_c / 'Common'}",
        f"-I{src_c / 'Include/X64'}",
        f"-I{staged / 'Mu_Basecore/MdePkg/Include'}",
        f"-I{staged / 'Mu_Basecore/MdePkg/Include/X64'}",
    ]
    cflags = [
        "-O2", "-fshort-wchar", "-fno-strict-aliasing", "-fwrapv",
        "-fno-delete-null-pointer-checks", "-Wno-deprecated-declarations",
        "-Wno-stringop-truncation", "-Wno-restrict", "-Wno-unused-result",
        "-Wno-format", "-Wno-pointer-sign", "-Wno-unused-variable",
    ]
    obj_dir = src_c / "obj_tools"
    obj_dir.mkdir(parents=True, exist_ok=True)
    genfw.parent.mkdir(parents=True, exist_ok=True)

    common_objs = []
    for f in common_files:
        src = src_c / "Common" / f
        obj = obj_dir / (src.stem + ".o")
        common_objs.append(str(obj))
        if not obj.is_file():
            subprocess.run([tc["gcc"], *cflags, *inc_flags, "-c", str(src), "-o", str(obj)], check=True)

    extra_libs = [] if tc["is_win"] else ["-luuid"]
    tools = [
        (f"GenFw{ext}", [src_c / "GenFw" / f for f in ("GenFw.c", "ElfConvert.c", "Elf32Convert.c", "Elf64Convert.c")]),
        (f"GenSec{ext}", [src_c / "GenSec/GenSec.c"]),
        (f"GenFfs{ext}", [src_c / "GenFfs/GenFfs.c"]),
    ]
    for name, srcs in tools:
        out_bin = src_c / "bin" / name
        if out_bin.is_file():
            continue
        objs = list(common_objs)
        for src in srcs:
            obj = obj_dir / (src.stem + ".o")
            objs.append(str(obj))
            if not obj.is_file():
                subprocess.run([tc["gcc"], *cflags, *inc_flags, "-c", str(src), "-o", str(obj)], check=True)
        subprocess.run([tc["gcc"], "-o", str(out_bin), *objs, *extra_libs], check=True)
    return genfw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", default="segue", help="Theme folder name under themes/")
    parser.add_argument("--upstream-ref", default="v0.17.0", help="Upstream tag/branch/commit of yzddmr6/onepluspad-2pro-macos")
    parser.add_argument("--work-dir", type=Path, default=REPO_ROOT / "work", help="Working cache directory")
    parser.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 4))
    parser.add_argument("--skip-verify", action="store_true")
    args = parser.parse_args()

    theme_dir = REPO_ROOT / "themes" / args.theme
    if not theme_dir.is_dir():
        sys.exit(f"Theme directory not found: {theme_dir}")

    tc = find_toolchain()
    repos_dir = args.work_dir / "repos"
    repos_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/6] Syncing upstream onepluspad-2pro-macos @ {args.upstream_ref} ...")
    project_dir = repos_dir / "onepluspad-2pro-macos"
    ensure_git_commit(tc["git"], project_dir, UPSTREAM_URL, args.upstream_ref)
    resolved_sha = subprocess.check_output([tc["git"], "-C", str(project_dir), "rev-parse", "--short=12", "HEAD"], text=True).strip()
    print(f"      Resolved HEAD = {resolved_sha}")

    pins = tomllib.loads((project_dir / "pins/firmware.lock.toml").read_text(encoding="utf-8"))
    safe_ref = re.sub(r"[^A-Za-z0-9._-]+", "_", args.upstream_ref)
    staged = args.work_dir / f"staged_{safe_ref}_{args.theme}_{resolved_sha}"
    if not staged.exists():
        staged.mkdir(parents=True, exist_ok=False)
        print(f"[2/6] Staging pinned firmware trees into {staged} ...")
        for tree in pins["tree"]:
            rel = tree["path"]
            name = Path(tree["url"].rstrip("/")).stem
            rdir = repos_dir / name
            ensure_git_commit(tc["git"], rdir, tree["url"], tree["commit"])
            dest = staged if rel == "." else (staged / rel)
            extract_archive(tc["git"], rdir, tree["commit"], dest, args.work_dir)

        unixnu_repo = repos_dir / "UniXNU"
        ensure_git_commit(tc["git"], unixnu_repo, pins["unixnu"]["url"], pins["unixnu"]["commit"])
        extract_archive(tc["git"], unixnu_repo, pins["unixnu"]["commit"], staged, args.work_dir, "package/UniXNUPkg")

        print("[3/6] Applying upstream board/Mu/boot-manager patches & staging DarwinLoader ...")
        apply_patch(tc["patch"], staged, git_blob(tc["git"], project_dir, "firmware/erhai/uefi-erhai.patch"))
        for p in sorted((staged / "Resources/MuPatches").glob("*.patch")):
            apply_patch(tc["patch"], staged / "Mu_Basecore", p.read_bytes())
        apply_patch(
            tc["patch"], staged,
            git_blob(tc["git"], project_dir, "firmware/boot-manager/unixnu-boot-manager.patch"),
            extra_args=("--fuzz=0",),
        )

        secpart = project_dir / "firmware/vendor/erhai/SecParti.cfg"
        subprocess.run(
            [sys.executable, str(project_dir / "tools/fw-stage-profile.py"),
             str(staged), str(project_dir / "firmware/diagnostic"), str(secpart)],
            check=True,
        )
        subprocess.run(
            [sys.executable, str(project_dir / "tools/boot-stage-darwin.py"),
             str(staged), "--esp-name", "macos_esp"],
            check=True,
        )
    else:
        print(f"[2/6] Reusing existing staged tree: {staged}")

    print(f"[4/6] Overlaying theme '{args.theme}' ...")
    unixnu_lib = staged / "package/UniXNUPkg/Library/UniXNULib"
    gen_assets = theme_dir / "gen_assets.py"
    if gen_assets.is_file():
        upstream_assets = project_dir / "firmware/boot-manager/generated/PickerAssets.h"
        subprocess.run(
            [sys.executable, str(gen_assets),
             "--orig-assets", str(upstream_assets),
             "--assets-dir", str(theme_dir / "assets"),
             "--out", str(unixnu_lib / "PickerAssets.h")],
            check=True,
        )
    else:
        shutil.copyfile(theme_dir / "PickerAssets.h", unixnu_lib / "PickerAssets.h")

    shutil.copyfile(theme_dir / "PickerLogic.h", unixnu_lib / "PickerLogic.h")
    shutil.copyfile(theme_dir / "UiPicker.c", unixnu_lib / "UiPicker.c")

    # Remove ghost lang focus slot if Menu.c still uses (Count + 1)
    menu_c = unixnu_lib / "Menu.c"
    menu_text = menu_c.read_text(encoding="utf-8")
    old_focus = "FocusCount        = Picker ? (Count + 1) : Count;"
    if old_focus in menu_text:
        menu_c.write_text(menu_text.replace(old_focus, "FocusCount        = Count;", 1), encoding="utf-8", newline="\n")

    print("[5/6] Compiling BaseTools & AARCH64 UniXNU.efi (CLANGPDB) ...")
    basetools = staged / "Mu_Basecore/BaseTools"
    genfw = build_basetools(staged, tc)

    conf = staged / "Conf"
    conf.mkdir(parents=True, exist_ok=True)
    for name in ("tools_def", "build_rule", "target"):
        shutil.copyfile(basetools / "Conf" / f"{name}.template", conf / f"{name}.txt")

    td = conf / "tools_def.txt"
    td_text = td.read_text(encoding="utf-8")
    make_name = Path(tc["make"]).name
    td_text = td_text.replace(
        "*_CLANGPDB_*_MAKE_PATH               = ENV(CLANG_HOST_BIN)make",
        f"*_CLANGPDB_*_MAKE_PATH               = {make_name}",
        1,
    )
    td_text = td_text.replace(
        "*_*_*_GENFW_PATH                   = GenFw",
        f"*_*_*_GENFW_PATH                   = {genfw.as_posix()}",
        1,
    )
    td.write_text(td_text, encoding="utf-8", newline="\n")

    cfg = tomllib.loads((staged / "Resources/Configs/erhai.toml").read_text(encoding="utf-8"))["uefi_fd"]
    sep = ";" if tc["is_win"] else ":"
    wrapper_dir = basetools / ("BinWrappers/WindowsLike" if tc["is_win"] else "BinWrappers/PosixLike")
    if not tc["is_win"]:
        for w in wrapper_dir.iterdir():
            if w.is_file():
                w.chmod(0o755)
    env = os.environ.copy()
    env["WORKSPACE"] = str(staged)
    env["EDK_TOOLS_PATH"] = str(basetools)
    env["BASE_TOOLS_PATH"] = str(basetools)
    env["CONF_PATH"] = str(conf)
    env["PACKAGES_PATH"] = sep.join(str(staged / p) for p in (
        "Platforms/OnePlus", "Mu_Basecore", "Common/Mu", "Common/Mu_OEM_Sample",
        "Silicon/Qualcomm", "Silicon/Silicium", "package",
    ))
    env["PYTHONPATH"] = str(basetools / "Source/Python")
    env["PYTHON_COMMAND"] = f'"{sys.executable}"' if (tc["is_win"] and " " in sys.executable) else sys.executable
    env["PYTHONHASHSEED"] = "0"
    env["SOURCE_DATE_EPOCH"] = "1790000000"
    env["CLANG_BIN"] = ""
    env["CLANG_HOST_BIN"] = ""
    env["PATH"] = sep.join([str(wrapper_dir), str(basetools / "Source/C/bin"), tc["clang_dir"], tc["gcc_dir"], env.get("PATH", "")])

    report = staged / "build-unixnu-report.txt"
    subprocess.run(
        [
            sys.executable, str(basetools / "Source/Python/build/build.py"),
            "-p", "erhaiPkg/erhai.dsc",
            "-m", "UniXNUPkg/Application/UniXNU/UniXNU.inf",
            "-a", "AARCH64", "-b", "DEBUG", "-t", "CLANGPDB",
            "-n", str(args.jobs),
            "-D", f"FD_BASE={hex(cfg['base'])}",
            "-D", f"FD_SIZE={hex(cfg['size'])}",
            "-D", f"FD_BLOCKS={hex(cfg['size'] // 4096)}",
            "-D", "ENABLE_SECUREBOOT=0",
            "-D", "MEMORY_PROTECTION=TRUE",
            "-D", "SHIP_MODE=FALSE",
            "-y", str(report),
        ],
        cwd=str(staged), env=env, check=True,
    )

    built_efi = staged / "Build/erhaiPkg/DEBUG_CLANGPDB/AARCH64/UniXNUPkg/Application/UniXNU/UniXNU/OUTPUT/UniXNU.efi"
    out_dir = REPO_ROOT / "releases" / f"{safe_ref}-{args.theme}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_efi = out_dir / f"UniXNU_{args.theme}.efi"
    shutil.copyfile(built_efi, out_efi)
    sha = hashlib.sha256(out_efi.read_bytes()).hexdigest()
    (out_dir / "SHA256SUMS.txt").write_text(
        f"{sha}  {out_efi.name}\n# Upstream: yzddmr6/onepluspad-2pro-macos {args.upstream_ref} ({resolved_sha})\n"
        f"# Size: {out_efi.stat().st_size} bytes\n",
        encoding="utf-8", newline="\n",
    )

    if not args.skip_verify:
        print("[6/6] Running 4-suite verification ...")
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/verify_efi.py"),
             "--efi", str(out_efi),
             "--staged", str(staged),
             "--upstream", str(project_dir)],
            check=True,
        )

    print(f"\nDONE! Ready-to-flash EFI: {out_efi} ({out_efi.stat().st_size} bytes, SHA-256: {sha})")


if __name__ == "__main__":
    main()
