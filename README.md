# erhai-boot-themes

OnePlus Pad 2 Pro（`erhai` / `OPD2413`）双系统 `UniXNU.efi` 自定义启动菜单主题库与一键重编工具链。  
基于上游项目 [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos)，用于长期保存各类自定义魔改启动主题，并在上游发布新版本（如 `v0.18.0`、`v0.19.0`）时快速同步重编。

---

## 当前收录主题

### 1. `segue`（纯黑无字极简风）

灵感与功能图标来自 [irisblur17/refind-segue](https://github.com/irisblur17/refind-segue)。

![Segue Boot Picker Preview](themes/segue/preview.png)

- **全屏纯黑无字**：`#000000` 纯黑画布（与平板黑边融为一体），正常启动画面零文字；仅在发生真实引导异常或确认弹窗时于底部安静提示。
- **完整保留全部功能**：
  - 上排：Apple（macOS）、Android（ColorOS）纯白高分图标（`320×320` 2-bit 抗锯齿 RLE，基线严格对齐）
  - 下排：4 枚细线纯白功能图标——重启 (`↻`)、关机 (`⏻`)、Fastboot (`⚡`)、安装与更新 (`⚙️`)
  - 选中态：标志性 Segue 白色圆角短横杠（`108×12` / `48×8`）
- **完整触控 + 实体键体验**：
  - 触控单点图标移动白条选中，**再点一次直接启动/执行**（内置 `NT36536` 触控固件）
  - 音量键无幽灵空槽循环切换 6 项，电源键直接确认启动
- **零风险安全机制**：
  - 通过上游官方 Gunyah 32 秒看门狗审计（`test_menu_watchdog.py` 0 违规）
  - 完整链接 `DarwinLoader`（`BOOT.BIN` 引导）
  - 部署脚本自动将原厂官方 `UniXNU.efi` 备份为 `EFI/UniXNU/UniXNU.prev.efi`（连续异常自动回退）

---

## 目录结构

```text
erhai-boot-themes/
├── themes/
│   └── segue/                     # Segue 主题源码、原始图标资产与生成器
│       ├── UiPicker.c             # 纯黑无字渲染器
│       ├── PickerLogic.h          # 居中触控热区布局（无隐藏语言空槽）
│       ├── PickerAssets.h         # 预生成的 RLE 图标与应急字库头文件
│       ├── gen_assets.py          # 可独立运行的图标 RLE 生成器
│       ├── assets/                # refind-segue 原始 PNG/SVG 功能图标
│       ├── unixnu.toml.example    # 配套启动配置模板（默认安卓、不倒计时）
│       └── preview.png            # 由实际 C 代码与 RLE 数组解码生成的实机仿真图
├── scripts/
│   ├── build_theme.py             # 一键同步上游指定版本并编译 ARM64 UniXNU.efi（支持 Windows/Linux）
│   ├── verify_efi.py              # 4 项自动校验（PE32+ / NT36536 / Watchdog / C 帧缓冲单测）
│   └── deploy_adb.ps1             # 一键通过 Root ADB 写入 macos_esp 并自动留存 UniXNU.prev.efi
├── releases/
│   └── v0.17.0-segue/             # 已校验成品（可直接刷入）
│       ├── UniXNU_segue.efi
│       └── SHA256SUMS.txt
└── .github/workflows/
    └── build-theme.yml            # 云端 GitHub Actions 一键同步上游新版本并编译
```

---

## 上游更新时如何同步重编？

### 方式 A：在 GitHub 网页上云端一键编译（最省事）

1. 打开本仓库 **Actions** → **Build Custom UniXNU Theme** → 点击 **Run workflow**。
2. 填写：
   - `theme`：`segue`（或后续新增的其他主题目录名）
   - `upstream_ref`：上游新版本 Tag 或 Commit（例如 `v0.18.0` 或 `main`）
3. 等待约 2 分钟编译并通过自动校验，直接下载生成的 Artifact `UniXNU_<theme>.efi` 即可。

### 方式 B：在本地 Windows / Linux 一键重编

前置工具：`Python 3.11+`（含 `Pillow`）、`Git`、`patch`、`LLVM`（`clang` / `lld-link` / `llvm-lib`）、`gcc`（编译 `GenFw`）。

```pwsh
# 例：同步上游 v0.18.0 并编译 segue 主题（支持代理 HTTP_PROXY / HTTPS_PROXY）
python scripts/build_theme.py --theme segue --upstream-ref v0.18.0
```

编译与 4 项校验全部通过后，成品会自动输出到 `releases/v0.18.0-segue/UniXNU_segue.efi` 并附带 `SHA256SUMS.txt`。

---

## 刷入平板（安全部署，绝不动 `boot_a`）

1. 平板进入安卓，连接电脑 USB，并在 KernelSU 中**临时**打开 `Shell` Root 开关。
2. 运行部署脚本（自动备份原厂 `UniXNU.efi` 到 `UniXNU.prev.efi` 并做 SHA-256 回读校验）：

```pwsh
pwsh -NoLogo -NoProfile -File scripts/deploy_adb.ps1 `
  -EfiPath releases/v0.17.0-segue/UniXNU_segue.efi `
  -TomlPath themes/segue/unixnu.toml.example
```

3. 刷入完成后**立刻关闭 KernelSU 的 `Shell` 开关**，重启即可看到新主题。

---

## 新增其他自定义主题的规范

后续再做其他风格（例如 OpenCore 彩色图标、毛玻璃、复古终端等），只需在 `themes/<主题名>/` 下放好：
- `UiPicker.c`
- `PickerLogic.h`
- `PickerAssets.h`（及可选的 `gen_assets.py` + `assets/`）
- `preview.png`

即可直接复用同一套 `scripts/build_theme.py`、云端 GitHub Actions 与部署脚本。

## 致谢

- 上游双系统引导框架与构建系统：[yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) & [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU)
- `segue` 主题美学与功能图标：[irisblur17/refind-segue](https://github.com/irisblur17/refind-segue)
