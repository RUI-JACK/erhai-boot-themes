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

### 2. `fallout`（辐射 RobCo CRT 荧光绿终端风）

灵感与原始素材来自 [AlexFyod/fallout-refind-theme](https://github.com/AlexFyod/fallout-refind-theme)（基于 shvchk 的 Fallout GRUB 主题）。

![Fallout RobCo CRT Boot Picker Preview](themes/fallout/preview.png)

- **完整复刻 RobCo 荧光绿 CRT 显示器**：圆角黑框 + 荧光绿渐亮边框 + CRT 垂直磷光渐变 + 四角暗角 + 16px 水平扫描线（选框切换时无缝重绘扫描线，零撕裂）。
- **经典视觉元素**：
  - 顶部居中：`ROBCO INDUSTRIES UNIFIED OPERATING SYSTEM / COPYRIGHT 2075-2077 ROBCO INDUSTRIES / -Display 1-`
  - 右下角：眨眼竖大拇指的避难所小子（Vault Boy）
  - 上排：`384×384` 原版磷光绿 Apple / Android 图标（带细线角标，选中时亮起半透明荧光绿圆角准星选框）
  - 下排：4 枚原版磷光绿功能图标——重启 (`↻`)、关机 (`⏻`)、Fastboot (`>_`)、安装与更新 (`⚙️`)
- **全功能触控 + 按键 + 零看门狗违规**：单点切换准星、再点启动；音量键无空槽循环 6 项；内嵌原厂 `NT36536` 触控固件与 `DarwinLoader`。

### 3. `purrr`（奶油手绘小猫本子风）

灵感与线稿算法来自 [FaeArtz/purrr-boot](https://github.com/FaeArtz/purrr-boot)（默认 `cream` 奶油手绘纸配色，生成器同时内置 `night` / `oled` / `purrr` 四套配色）。

![purrr-boot Cat Sketchbook Preview](themes/purrr/preview.png)

- **8 色调色板 RLE 全彩还原**：温暖奶油手绘纸底色 `#F3ECDF` + 深炭黑墨线 + 粉色猫腮红 + 米色虚线缝线软垫选框。
- **萌系专属猫猫布局**：
  - 左上角：猫头线稿 + `purrr` 徽标
  - 右下角：在斜纹小毯子上打盹的小猫 + 斜向飘起的 `z z Z`
  - 上排：坐姿苹果项圈猫（macOS）+ 伸懒腰安卓项圈猫（Android），选中时卧在缝线软垫上
  - 下排：4 枚猫头轮廓功能图标——重启 (`↻`)、关机 (`⏻`)、Fastboot (`>_`)、安装与更新（芯片）
- **全功能触控 + 按键 + 零看门狗违规**：单点切换猫猫软垫、再点启动；内嵌原厂 `NT36536` 触控固件与 `DarwinLoader`。

### 4. `neon`（迈阿密落日合成波霓虹风）

灵感与图标风格化算法来自 [FaeArtz/neon-theme](https://github.com/FaeArtz/neon-theme)（基于 RONBM 图标库重绘）。

![Neon Vice City Synthwave Boot Picker Preview](themes/neon/preview.png)

- **256 色全彩带透明辉光 RLE + 可选 3K 自定义高清壁纸**：
  - 支持直接从 `EFI/UniXNU/neon_bg.ebg` 加载任意 24-bit 3K 高清壁纸（例如 Rockstar 官方免费发布的 GTA VI 落日封面，可通过安卓端 App 一键从相册选图写入，无需重编）；未设置壁纸时自动兜底内置 Vice City 落日 + Outrun 太阳 + 霓虹网格 + 棕榈剪影
  - 左上角发光条纹小太阳 + Audiowide 粉紫霓虹 `neon` 徽标
  - 上排：内嵌棕榈树剪影与夕阳渐变的 Apple / Android 高分图标 + 双管粉紫发光霓虹选框
  - 下排：4 枚粉橙霓虹灯管轮廓功能图标（重启 / 关机 / Fastboot / 安装与更新）
- **全功能触控 + 按键 + 零看门狗违规**：单点移动霓虹选框、再点启动；内嵌原厂 `NT36536` 触控固件与 `DarwinLoader`。

### 5. `minimal`（柔雾渐变极简无字风）

灵感与原版壁纸素材来自 [evanpurkhiser/rEFInd-minimal](https://github.com/evanpurkhiser/rEFInd-minimal)（Minimalist Wallpaper by LeonardoAlanB）。

![rEFInd-minimal Frosted Mist Boot Picker Preview](themes/minimal/preview.png)

- **原版柔雾渐变壁纸 + 零色带渲染**：将原版 `background.png` 采样为 `48×34` 控制网格（仅 4.9 KB），在 UEFI 纯 C 中以定点双线性插值 + `4×4` Bayer 有序抖动还原 3K 无色带雾面渐变；整份 EFI 仅 ~480 KB。
- **纯无字极简美学**：
  - 正常界面零文字，纯净留白
  - 上排：高分抗锯齿深炭黑 `#1A1A1A` Apple / Android 扁平剪影（基线对齐），选中态为标志性底部小三角 `▲`
  - 下排：4 枚纤细炭黑极简功能图标——重启 (`↻`)、关机 (`⏻`)、Fastboot (`⚡`)、安装与更新 (`⚙`)，选中态为原版半透明毛玻璃白圆盘
- **全功能触控 + 按键 + 零看门狗违规**：单点切换、再点启动；音量键无空槽循环 6 项；内嵌原厂 `NT36536` 触控固件与 `DarwinLoader`。

### 6. `calm`（虚化雪山暮色静谧风）

灵感与原始素材来自 [fatelessdev/rEFInd-calm](https://github.com/fatelessdev/rEFInd-calm)（源自 [lukechilds/refind-ambience](https://github.com/lukechilds/refind-ambience)）。

![rEFInd-calm Alpine Twilight Boot Picker Preview](themes/calm/preview.png)

- **虚化雪山暮色壁纸 + 无字纯净天空**：将原版暮色雪山壁纸无痕去除顶部 `rEFInd` 字样并采样为 `128×90` 控制网格（仅 34.5 KB），在 UEFI 纯 C 中以定点双线性插值 + `4×4` Bayer 抖动还原 3K 零色带景深摄影感；整份 EFI 仅 ~509 KB。
- **纯净高对比雪白图标**：
  - 上排：带柔和阴影衬底的纯白高分 Apple / 原版 `rEFInd-calm` Android 剪影，选中态为标志性纯白圆角横杠 (`━━━`)
  - 下排：4 枚原版粗线条纯白功能图标——重启 (`↻`)、关机 (`⏻`)、Fastboot (`⚡`)、安装与更新（8 针芯片），选中态为标志性纯白小三角 (`▲`)
- **全功能触控 + 按键 + 零看门狗违规**：单点切换、再点启动；音量键无空槽循环 6 项；内嵌原厂 `NT36536` 触控固件与 `DarwinLoader`。

---

## 目录结构

```text
erhai-boot-themes/
├── themes/
│   ├── segue/                     # Segue 纯黑无字极简主题
│   ├── fallout/                   # Fallout RobCo CRT 荧光绿终端主题（含避难所小子）
│   ├── purrr/                     # purrr 奶油手绘小猫本子风（支持 cream/night/oled/purrr 4 配色）
│   ├── neon/                      # Neon 迈阿密落日合成波霓虹风（全彩 256-RGBA 辉光）
│   ├── minimal/                   # rEFInd-minimal 柔雾渐变极简无字风（48×34 双线性抖动壁纸）
│   └── calm/                      # rEFInd-calm 虚化雪山暮色静谧风（128×90 景深暮色壁纸）
├── scripts/
│   ├── build_theme.py             # 一键同步上游指定版本并编译 ARM64 UniXNU.efi（支持 Windows/Linux）
│   ├── verify_efi.py              # 4 项自动校验（PE32+ / NT36536 / Watchdog / C 帧缓冲单测）
│   └── deploy_adb.ps1             # 一键通过 Root ADB 写入 macos_esp 并自动留存 UniXNU.prev.efi
├── releases/
│   ├── v1.2.0-segue/              # Segue（v1.2.0 正式版底座 · 按键秒响应）
│   ├── v1.2.0-fallout/            # Fallout（v1.2.0 正式版底座 · 按键秒响应）
│   ├── v1.2.0-purrr/              # purrr（v1.2.0 正式版底座 · 按键秒响应）
│   ├── v1.2.0-neon/               # Neon（v1.2.0 正式版底座 · 支持 3K 自定义壁纸）
│   ├── v1.2.0-minimal/            # Minimal（v1.2.0 正式版底座 · 按键秒响应）
│   ├── v1.2.0-calm/               # Calm（v1.2.0 正式版底座 · 按键秒响应）
│   ├── v1.1.0-*/                  # 旧版 v1.1.0 历史归档
│   ├── v1.0.0-*/                  # 旧版 v1.0.0 历史归档
│   ├── v0.17.0-*/                 # 旧版 v0.17.0 历史归档
│   └── app-v2.2.0/                # 安卓平板端「Erhai 引导主题」一键切换 APK（一键同步自动拉取最新 v1.2.0 主题）
├── android-app/                   # 安卓原生 APK 源码与无 Gradle 一键构建脚本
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

### 方式 1：直接在平板上用「Erhai 引导主题」APK 一键切换（推荐）

安装 [ErhaiBootThemes-v2.2.0.apk](releases/app-v2.2.0/ErhaiBootThemes-v2.2.0.apk)，在 KernelSU 中仅授权给这一个 App（可保持 `Shell` 开关关闭，并把 `com.ray.erhaiboot` 加入 HMA-OSS 隐藏名单）：
- 离线内置基于 **`v1.0.0` 正式版** 编译的 `Segue` / `Fallout` / `purrr` / `Neon` / `Minimal` / `Calm` + `v1.0.0` 原厂官方原版（带高清实机预览卡片）；
- 支持为 `Neon` 主题一键从平板相册挑选 3K 自定义高清壁纸（如 GTA 6 官方封面）写入 `macos_esp`，无需重编 `.efi`；
- 支持导入本地 `.efi`、修改 `unixnu.toml`（默认系统 / 倒计时 / 界面模式）；
- 顶部 **一键同步** 自动拉取全部云端新版主题并原地覆盖旧版本（同时自动检测新版 App，长按可修改仓库/Token）；
- 内置 PE32+ ARM64 + `DarwinLoader` + SHA-256 校验，每次写入自动留存 `UniXNU.prev.efi` 兜底。

### 方式 2：电脑 ADB 脚本刷入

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
- `fallout` 主题 CRT 背景、避难所小子与磷光绿图标：[AlexFyod/fallout-refind-theme](https://github.com/AlexFyod/fallout-refind-theme)
- `purrr` 主题手绘小猫线稿与配色方案：[FaeArtz/purrr-boot](https://github.com/FaeArtz/purrr-boot)
- `neon` 主题夕阳棕榈图标风格化与霓虹配色：[FaeArtz/neon-theme](https://github.com/FaeArtz/neon-theme) & [RONBM](https://github.com/gutlessCGH/RONBM)
- `minimal` 主题极简美学与柔雾壁纸：[evanpurkhiser/rEFInd-minimal](https://github.com/evanpurkhiser/rEFInd-minimal)（Minimalist Wallpaper by LeonardoAlanB）
- `calm` 主题暮色雪山壁纸与极简纯白图标：[fatelessdev/rEFInd-calm](https://github.com/fatelessdev/rEFInd-calm) & [lukechilds/refind-ambience](https://github.com/lukechilds/refind-ambience)
