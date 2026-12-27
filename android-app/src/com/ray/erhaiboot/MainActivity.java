package com.ray.erhaiboot;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Outline;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int REQ_IMPORT_EFI = 1001;
    private static final int REQ_PICK_WALLPAPER = 1002;
    private static final String PREFS = "erhai_boot_prefs";
    private static final String KEY_REPO = "gh_repo";
    private static final String KEY_TOKEN = "gh_token";
    private static final String DEFAULT_REPO = "RUI-JACK/erhai-boot-themes";

    private static final int COL_BG = 0xFF0B0C10;
    private static final int COL_CARD = 0xFF141720;
    private static final int COL_CARD_BORDER = 0xFF232836;
    private static final int COL_CARD_ACTIVE_BORDER = 0xFF34D399;
    private static final int COL_SURFACE2 = 0xFF1C202C;
    private static final int COL_TEXT = 0xFFF4F6FA;
    private static final int COL_SUBTEXT = 0xFF949CAE;
    private static final int COL_ACCENT = 0xFF4DA3FF;
    private static final int COL_GREEN = 0xFF34D399;
    private static final int COL_AMBER = 0xFFF5B971;
    private static final int COL_DANGER = 0xFFEF6B73;

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private LinearLayout rootContent;
    private LinearLayout statusContainer;
    private LinearLayout cardsContainer;
    private ProgressBar busyBar;
    private TextView busyText;
    private View busyOverlay;

    private final List<ThemeItem> allThemes = new ArrayList<>();
    private EspManager.EspStatus currentEsp;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildUi();
        reloadThemesAndInspect();
    }

    @Override
    public void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        renderThemeCards();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        executor.shutdownNow();
    }

    private void buildUi() {
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(COL_BG);

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(COL_BG);

        rootContent = new LinearLayout(this);
        rootContent.setOrientation(LinearLayout.VERTICAL);
        rootContent.setPadding(dp(20), dp(16), dp(20), dp(28));
        scroll.addView(rootContent, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        // Top Header
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(dp(4), dp(6), dp(4), dp(14));

        TextView title = new TextView(this);
        title.setText("Erhai 引导主题");
        title.setTextColor(COL_TEXT);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 26);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("OnePlus Pad 2 Pro · macos_esp 安全主题切换与 GitHub 同步");
        subtitle.setTextColor(COL_SUBTEXT);
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        subtitle.setPadding(0, dp(3), 0, dp(12));
        header.addView(subtitle);

        // Action Bar (horizontally wrapping row of pills)
        LinearLayout actionRow1 = new LinearLayout(this);
        actionRow1.setOrientation(LinearLayout.HORIZONTAL);
        actionRow1.addView(makeActionPill("刷新状态", COL_SURFACE2, COL_TEXT, v -> reloadThemesAndInspect()), lpWeight(1, 0, 0, 8, 0));
        actionRow1.addView(makeActionPill("启动设置", COL_SURFACE2, COL_TEXT, v -> showBootSettingsDialog()), lpWeight(1, 0, 0, 8, 0));
        actionRow1.addView(makeActionPill("导入 .efi", COL_SURFACE2, COL_TEXT, v -> launchLocalImport()), lpWeight(1, 0, 0, 8, 0));
        Button syncBtn = makeActionPill("一键同步", 0xFF1B3354, COL_ACCENT, v -> startOneClickSync());
        syncBtn.setOnLongClickListener(v -> {
            showGitHubRepoSettingsDialog();
            return true;
        });
        actionRow1.addView(syncBtn, lpWeight(1, 0, 0, 8, 0));
        actionRow1.addView(makeActionPill("重启平板", 0xFF3A1D22, COL_DANGER, v -> confirmReboot()), lpWeight(1, 0, 0, 0, 0));
        header.addView(actionRow1);
        rootContent.addView(header);

        statusContainer = new LinearLayout(this);
        statusContainer.setOrientation(LinearLayout.VERTICAL);
        rootContent.addView(statusContainer);

        TextView secTitle = new TextView(this);
        secTitle.setText("可用主题");
        secTitle.setTextColor(COL_TEXT);
        secTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        secTitle.setTypeface(Typeface.DEFAULT_BOLD);
        secTitle.setPadding(dp(4), dp(18), dp(4), dp(10));
        rootContent.addView(secTitle);

        cardsContainer = new LinearLayout(this);
        cardsContainer.setOrientation(LinearLayout.VERTICAL);
        rootContent.addView(cardsContainer);

        frame.addView(scroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // Busy overlay
        LinearLayout overlay = new LinearLayout(this);
        overlay.setOrientation(LinearLayout.VERTICAL);
        overlay.setGravity(Gravity.CENTER);
        overlay.setBackgroundColor(0xCC0B0C10);
        overlay.setClickable(true);
        overlay.setVisibility(View.GONE);

        busyBar = new ProgressBar(this);
        overlay.addView(busyBar);
        busyText = new TextView(this);
        busyText.setTextColor(COL_TEXT);
        busyText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        busyText.setPadding(dp(24), dp(14), dp(24), 0);
        busyText.setGravity(Gravity.CENTER);
        overlay.addView(busyText);

        busyOverlay = overlay;
        frame.addView(overlay, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // Edge-to-edge WindowInsets for Android 15 / ColorOS 16
        frame.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            scroll.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });

        setContentView(frame);
        WindowInsetsController ctrl = getWindow().getInsetsController();
        if (ctrl != null) {
            ctrl.setSystemBarsAppearance(0, WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS);
            ctrl.setSystemBarsAppearance(0, WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
        }
    }

    private void setBusy(boolean busy, String msg) {
        mainHandler.post(() -> {
            busyOverlay.setVisibility(busy ? View.VISIBLE : View.GONE);
            if (msg != null) busyText.setText(msg);
        });
    }

    private void reloadThemesAndInspect() {
        setBusy(true, "正在读取 macos_esp 状态...");
        executor.execute(() -> {
            List<ThemeItem> loaded = loadAllThemes();
            EspManager.EspStatus status = EspManager.inspectEsp();
            mainHandler.post(() -> {
                allThemes.clear();
                allThemes.addAll(loaded);
                currentEsp = status;
                renderStatusCard();
                renderThemeCards();
                setBusy(false, null);
            });
        });
    }

    private List<ThemeItem> loadAllThemes() {
        List<ThemeItem> list = new ArrayList<>();
        try (InputStream is = getAssets().open("themes.json")) {
            byte[] buf = readAllBytes(is);
            JSONArray arr = new JSONArray(new String(buf, StandardCharsets.UTF_8));
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.getJSONObject(i);
                String prev = o.optString("preview", "");
                list.add(new ThemeItem(
                        o.getString("id"),
                        o.getString("name"),
                        o.optString("subtitle", ""),
                        o.optString("version", ""),
                        o.optString("sha256", ""),
                        o.optString("sourceType", "builtin"),
                        o.getString("efi"),
                        prev.isEmpty() ? null : prev
                ));
            }
        } catch (Exception ignored) {}

        // Merge cached cloud themes cleanly:
        // 1) Automatically drop outdated cloud themes whose base version is older than the App's built-in version
        //    (e.g. old v0.17.0-* caches are hidden once the App upgrades to v1.0.0).
        // 2) If a cloud theme has a NEWER version for the same theme key (e.g. v1.1.0-calm over v1.0.0-calm),
        //    overwrite the older built-in card in place.
        String maxBuiltinVer = "";
        for (ThemeItem b : list) {
            if (GitHubSync.compareSemver(b.version, maxBuiltinVer) > 0) maxBuiltinVer = b.version;
        }
        List<ThemeItem> cloud = GitHubSync.loadCachedCloudThemes(this);
        for (ThemeItem c : cloud) {
            if (!maxBuiltinVer.isEmpty() && GitHubSync.compareSemver(c.version, maxBuiltinVer) < 0) {
                continue;
            }
            boolean handled = false;
            String cKey = GitHubSync.extractLocalKey(c);
            for (int i = 0; i < list.size(); i++) {
                ThemeItem b = list.get(i);
                if (!c.sha256.isEmpty() && c.sha256.equalsIgnoreCase(b.sha256)) {
                    handled = true;
                    break;
                }
                if (!cKey.isEmpty() && cKey.equalsIgnoreCase(GitHubSync.extractLocalKey(b))) {
                    if (GitHubSync.compareSemver(c.version, b.version) >= 0) {
                        list.set(i, c);
                    }
                    handled = true;
                    break;
                }
            }
            if (!handled) list.add(0, c);
        }
        return list;
    }

    private ThemeItem findThemeBySha(String sha) {
        if (sha == null || sha.isEmpty()) return null;
        for (ThemeItem t : allThemes) {
            if (sha.equalsIgnoreCase(t.sha256)) return t;
        }
        return null;
    }

    private void renderStatusCard() {
        statusContainer.removeAllViews();
        LinearLayout card = makeCard(COL_CARD, COL_CARD_BORDER, 16);
        card.setPadding(dp(18), dp(16), dp(18), dp(16));

        if (currentEsp == null || !currentEsp.rootOk) {
            TextView warn = new TextView(this);
            warn.setText("未获取到 Root 权限");
            warn.setTextColor(COL_AMBER);
            warn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
            warn.setTypeface(Typeface.DEFAULT_BOLD);
            card.addView(warn);

            TextView detail = new TextView(this);
            detail.setText("请打开 KernelSU → 超级用户 → 允许「Erhai 主题」使用 Root 权限（Shell 开关可保持关闭），授权后点击上方「刷新状态」。\n\n详情："
                    + (currentEsp == null ? "未知错误" : currentEsp.error));
            detail.setTextColor(COL_SUBTEXT);
            detail.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
            detail.setPadding(0, dp(6), 0, 0);
            card.addView(detail);
            statusContainer.addView(card);
            return;
        }

        ThemeItem activeTheme = findThemeBySha(currentEsp.activeSha256);
        ThemeItem prevTheme = findThemeBySha(currentEsp.prevSha256);

        LinearLayout topLine = new LinearLayout(this);
        topLine.setOrientation(LinearLayout.HORIZONTAL);
        topLine.setGravity(Gravity.CENTER_VERTICAL);

        TextView dot = new TextView(this);
        dot.setText("●  当前生效：");
        dot.setTextColor(COL_GREEN);
        dot.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        dot.setTypeface(Typeface.DEFAULT_BOLD);
        topLine.addView(dot);

        TextView activeName = new TextView(this);
        String nameStr = activeTheme != null
                ? activeTheme.name + " (" + activeTheme.version + ")"
                : "自定义 UniXNU.efi (" + shortSha(currentEsp.activeSha256) + ")";
        activeName.setText(nameStr);
        activeName.setTextColor(COL_TEXT);
        activeName.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        activeName.setTypeface(Typeface.DEFAULT_BOLD);
        topLine.addView(activeName);
        card.addView(topLine);

        String prevLabel = prevTheme != null
                ? prevTheme.name + " (" + shortSha(currentEsp.prevSha256) + ")"
                : (currentEsp.prevSha256.isEmpty() ? "未检测到" : shortSha(currentEsp.prevSha256));
        String timeoutLabel = currentEsp.timeoutSec < 0 ? "不倒计时" : (currentEsp.timeoutSec + " 秒");

        String bgLine = currentEsp.hasNeonWallpaper
                ? ("\nNeon 自定义壁纸：已设置 (" + String.format("%.1f MB", currentEsp.neonWallpaperSize / (1024.0 * 1024.0)) + ")")
                : "";

        TextView meta = new TextView(this);
        meta.setText(
                "当前 SHA-256：" + shortSha(currentEsp.activeSha256) + " · 大小 " + (currentEsp.activeSize / 1024) + " KB\n"
                + "自动兜底备份 (UniXNU.prev.efi)：" + prevLabel + "\n"
                + "启动配置：默认 " + currentEsp.defaultOs + " · " + timeoutLabel + " · 界面模式 " + currentEsp.uiTheme
                + bgLine
        );
        meta.setTextColor(COL_SUBTEXT);
        meta.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        meta.setLineSpacing(dp(3), 1.0f);
        meta.setPadding(0, dp(8), 0, 0);
        card.addView(meta);

        statusContainer.addView(card);
    }

    private void renderThemeCards() {
        cardsContainer.removeAllViews();
        int screenWidthDp = getResources().getConfiguration().screenWidthDp;
        int cols = screenWidthDp >= 700 ? 2 : 1;

        LinearLayout row = null;
        int colIdx = 0;
        for (ThemeItem item : allThemes) {
            if (colIdx == 0) {
                row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
                rlp.bottomMargin = dp(14);
                cardsContainer.addView(row, rlp);
            }
            View card = createThemeCard(item);
            LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
            if (cols == 2 && colIdx == 0) clp.rightMargin = dp(14);
            row.addView(card, clp);

            colIdx = (colIdx + 1) % cols;
        }
        // Balance last row if odd count in 2-column mode
        if (cols == 2 && colIdx == 1 && row != null) {
            View spacer = new View(this);
            row.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1.0f));
        }
    }

    private View createThemeCard(ThemeItem item) {
        boolean isActive = currentEsp != null && currentEsp.rootOk
                && !item.sha256.isEmpty()
                && item.sha256.equalsIgnoreCase(currentEsp.activeSha256);

        LinearLayout card = makeCard(COL_CARD, isActive ? COL_CARD_ACTIVE_BORDER : COL_CARD_BORDER, 18);
        card.setPadding(dp(14), dp(14), dp(14), dp(14));

        // Preview image (or clean dark placeholder for stock)
        FrameLayout previewBox = new FrameLayout(this);
        previewBox.setBackgroundColor(0xFF090A0E);
        previewBox.setClipToOutline(true);
        previewBox.setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), dp(12));
            }
        });

        int previewH = dp(260);
        Bitmap bmp = loadPreviewBitmap(item);
        if (bmp != null) {
            ImageView iv = new ImageView(this);
            iv.setImageBitmap(bmp);
            iv.setScaleType(ImageView.ScaleType.FIT_CENTER);
            String bgKey = GitHubSync.extractLocalKey(item);
            if ("purrr".equals(bgKey)) previewBox.setBackgroundColor(0xFFF3ECDF);
            else if ("fallout".equals(bgKey)) previewBox.setBackgroundColor(0xFF030603);
            else if ("neon".equals(bgKey)) previewBox.setBackgroundColor(0xFF130726);
            else if ("minimal".equals(bgKey)) previewBox.setBackgroundColor(0xFFD3DDD5);
            else if ("calm".equals(bgKey)) previewBox.setBackgroundColor(0xFF182528);
            else previewBox.setBackgroundColor(0xFF000000);
            previewBox.addView(iv, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, previewH));
        } else {
            TextView placeholder = new TextView(this);
            placeholder.setText(item.version + "\n原厂官方 UniXNU.efi");
            placeholder.setTextColor(COL_SUBTEXT);
            placeholder.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
            placeholder.setTypeface(Typeface.DEFAULT_BOLD);
            placeholder.setGravity(Gravity.CENTER);
            previewBox.addView(placeholder, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, previewH));
        }

        // Badge in top-right of preview
        TextView badge = new TextView(this);
        if (isActive) {
            badge.setText("当前生效");
            badge.setTextColor(0xFF06281C);
            badge.setBackground(makeRounded(COL_GREEN, 0, 10));
        } else if ("cloud".equals(item.sourceType)) {
            badge.setText("GitHub 云端");
            badge.setTextColor(0xFFFFFFFF);
            badge.setBackground(makeRounded(0xCC2563EB, 0, 10));
        } else if ("stock".equals(item.sourceType)) {
            badge.setText("官方原版");
            badge.setTextColor(COL_TEXT);
            badge.setBackground(makeRounded(0xCC374151, 0, 10));
        } else {
            badge.setText("内置离线");
            badge.setTextColor(COL_TEXT);
            badge.setBackground(makeRounded(0xCC1F2430, 0, 10));
        }
        badge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        badge.setTypeface(Typeface.DEFAULT_BOLD);
        badge.setPadding(dp(10), dp(4), dp(10), dp(4));
        FrameLayout.LayoutParams blp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.END);
        blp.topMargin = dp(10);
        blp.rightMargin = dp(10);
        previewBox.addView(badge, blp);

        card.addView(previewBox, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, previewH));

        // Title + meta
        TextView name = new TextView(this);
        name.setText(item.name);
        name.setTextColor(COL_TEXT);
        name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        name.setTypeface(Typeface.DEFAULT_BOLD);
        name.setPadding(dp(2), dp(12), dp(2), dp(2));
        card.addView(name);

        TextView sub = new TextView(this);
        sub.setText(item.subtitle + "\n版本：" + item.version + " · SHA-256：" + shortSha(item.sha256));
        sub.setTextColor(COL_SUBTEXT);
        sub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        sub.setLineSpacing(dp(2), 1.0f);
        sub.setPadding(dp(2), 0, dp(2), dp(12));
        card.addView(sub);

        // Apply button (plus dedicated "换壁纸" button on Neon theme card)
        Button btn = makeActionPill(
                isActive ? "已激活（点击重刷）" : ("stock".equals(item.sourceType) ? "还原原厂官方版" : "应用此主题"),
                isActive ? COL_SURFACE2 : COL_ACCENT,
                isActive ? COL_GREEN : 0xFF07111F,
                v -> confirmAndFlashTheme(item));
        if ("neon".equals(GitHubSync.extractLocalKey(item))) {
            LinearLayout btnRow = new LinearLayout(this);
            btnRow.setOrientation(LinearLayout.HORIZONTAL);
            btnRow.addView(btn, new LinearLayout.LayoutParams(0, dp(44), 1.65f));
            Button bgBtn = makeActionPill("换壁纸", 0xFF2D1B4E, 0xFFE8B4FF, v -> showWallpaperDialog());
            LinearLayout.LayoutParams bgLp = new LinearLayout.LayoutParams(0, dp(44), 1.0f);
            bgLp.leftMargin = dp(8);
            btnRow.addView(bgBtn, bgLp);
            card.addView(btnRow, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, dp(44)));
        } else {
            card.addView(btn, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, dp(44)));
        }

        return card;
    }

    private Bitmap loadPreviewBitmap(ThemeItem item) {
        // Show user's custom 3K wallpaper thumbnail directly on Neon card when configured on ESP
        if ("neon".equals(GitHubSync.extractLocalKey(item))
                && currentEsp != null && currentEsp.hasNeonWallpaper) {
            File customThumb = new File(getFilesDir(), "neon_custom_preview.png");
            if (customThumb.isFile()) {
                Bitmap customBmp = BitmapFactory.decodeFile(customThumb.getAbsolutePath());
                if (customBmp != null) return customBmp;
            }
        }
        if (item.previewPath == null || item.previewPath.isEmpty()) return null;
        try {
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inSampleSize = item.isAsset() ? 1 : 2;
            if (item.isAsset()) {
                try (InputStream is = getAssets().open(item.previewPath)) {
                    return BitmapFactory.decodeStream(is, null, opts);
                }
            } else {
                return BitmapFactory.decodeFile(item.previewPath, opts);
            }
        } catch (Exception e) {
            return null;
        }
    }

    private void confirmAndFlashTheme(ThemeItem item) {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("切换启动主题")
                .setMessage("确认将「" + item.name + "」写入 macos_esp？\n\n"
                        + "• 写入前自动校验 PE32+ ARM64 与 DarwinLoader\n"
                        + "• 当前正常版本会自动备份到 UniXNU.prev.efi 兜底\n"
                        + "• 绝不触碰 boot_a 分区")
                .setPositiveButton("立即写入", (d, w) -> doFlashTheme(item))
                .setNegativeButton("取消", null)
                .show();
    }

    private void doFlashTheme(ThemeItem item) {
        setBusy(true, "正在校验并写入「" + item.name + "」...");
        executor.execute(() -> {
            try {
                byte[] bytes;
                if (item.isAsset()) {
                    try (InputStream is = getAssets().open(item.efiPath)) {
                        bytes = readAllBytes(is);
                    }
                } else {
                    try (FileInputStream fis = new FileInputStream(item.efiPath)) {
                        bytes = readAllBytes(fis);
                    }
                }
                boolean ensurePicker = !"stock".equals(item.sourceType);
                EspManager.OpResult res = EspManager.flashEfi(this, bytes, item.sha256, ensurePicker);
                EspManager.EspStatus status = EspManager.inspectEsp();
                mainHandler.post(() -> {
                    currentEsp = status;
                    renderStatusCard();
                    renderThemeCards();
                    setBusy(false, null);
                    showFlashResultDialog(res);
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    setBusy(false, null);
                    showInfoDialog("读取主题失败", e.getMessage());
                });
            }
        });
    }

    private void showFlashResultDialog(EspManager.OpResult res) {
        AlertDialog.Builder b = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(res.ok ? "切换成功" : "操作失败")
                .setMessage(res.message);
        if (res.ok) {
            b.setPositiveButton("立刻重启看效果", (d, w) -> confirmReboot());
            b.setNegativeButton("稍后重启", null);
        } else {
            b.setPositiveButton("知道了", null);
        }
        b.show();
    }

    private void launchLocalImport() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        startActivityForResult(intent, REQ_IMPORT_EFI);
    }

    private void showWallpaperDialog() {
        boolean hasBg = currentEsp != null && currentEsp.hasNeonWallpaper;
        String[] opts = hasBg
                ? new String[]{"从相册选图更换壁纸（自动适配 3K）", "恢复默认迈阿密合成波落日"}
                : new String[]{"从相册选图设置 Neon 高清壁纸（支持 GTA 6 封面 / 任意图）"};
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("Neon 自定义壁纸")
                .setItems(opts, (d, which) -> {
                    if (which == 0) {
                        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                        intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType("image/*");
                        startActivityForResult(intent, REQ_PICK_WALLPAPER);
                    } else {
                        setBusy(true, "正在恢复默认合成波落日...");
                        executor.execute(() -> {
                            EspManager.OpResult res = EspManager.clearNeonWallpaper(this);
                            EspManager.EspStatus st = EspManager.inspectEsp();
                            mainHandler.post(() -> {
                                currentEsp = st;
                                renderStatusCard();
                                renderThemeCards();
                                setBusy(false, null);
                                Toast.makeText(this, res.message, Toast.LENGTH_LONG).show();
                            });
                        });
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void handlePickedWallpaper(Uri uri) {
        setBusy(true, "正在裁剪并写入 3K 高清壁纸到 macos_esp...");
        executor.execute(() -> {
            Bitmap bmp = null;
            try {
                // First pass: inspect bounds to avoid OOM on huge 50MP photos
                BitmapFactory.Options bounds = new BitmapFactory.Options();
                bounds.inJustDecodeBounds = true;
                try (InputStream is = getContentResolver().openInputStream(uri)) {
                    if (is == null) throw new IllegalStateException("无法打开所选图片");
                    BitmapFactory.decodeStream(is, null, bounds);
                }
                int sample = 1;
                while ((bounds.outWidth / sample) > 3840 && (bounds.outHeight / sample) > 2800) {
                    sample *= 2;
                }
                BitmapFactory.Options opts = new BitmapFactory.Options();
                opts.inSampleSize = sample;
                opts.inPreferredConfig = Bitmap.Config.ARGB_8888;
                try (InputStream is2 = getContentResolver().openInputStream(uri)) {
                    if (is2 == null) throw new IllegalStateException("无法读取所选图片");
                    bmp = BitmapFactory.decodeStream(is2, null, opts);
                }
                if (bmp == null) throw new IllegalStateException("无法解码该图片格式");

                EspManager.OpResult res = EspManager.writeNeonWallpaper(this, bmp);
                EspManager.EspStatus st = EspManager.inspectEsp();
                mainHandler.post(() -> {
                    currentEsp = st;
                    renderStatusCard();
                    renderThemeCards();
                    setBusy(false, null);
                    showInfoDialog(res.ok ? "壁纸已设置" : "壁纸设置失败", res.message);
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    setBusy(false, null);
                    showInfoDialog("读取壁纸失败", e.getMessage());
                });
            } finally {
                if (bmp != null) bmp.recycle();
            }
        });
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || data == null || data.getData() == null) return;
        if (requestCode == REQ_IMPORT_EFI) {
            handleImportedUri(data.getData());
        } else if (requestCode == REQ_PICK_WALLPAPER) {
            handlePickedWallpaper(data.getData());
        }
    }

    private void handleImportedUri(Uri uri) {
        setBusy(true, "正在校验本地 .efi 文件...");
        executor.execute(() -> {
            try (InputStream is = getContentResolver().openInputStream(uri)) {
                if (is == null) throw new IllegalStateException("无法打开所选文件");
                byte[] bytes = readAllBytes(is);
                EfiValidator.ValidationResult vr = EfiValidator.validate(bytes, null);
                mainHandler.post(() -> {
                    setBusy(false, null);
                    if (!vr.ok) {
                        showInfoDialog("安全校验未通过", vr.error);
                        return;
                    }
                    new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                            .setTitle("本地 EFI 校验通过")
                            .setMessage("PE32+ ARM64 EFI_APPLICATION + DarwinLoader 校验通过！\n\n"
                                    + "大小：" + vr.size + " 字节\n"
                                    + "SHA-256：" + vr.sha256 + "\n\n确认立即刷入 macos_esp？")
                            .setPositiveButton("立即刷入", (d, w) -> {
                                setBusy(true, "正在刷入本地 EFI...");
                                executor.execute(() -> {
                                    EspManager.OpResult res = EspManager.flashEfi(this, bytes, vr.sha256, true);
                                    EspManager.EspStatus st = EspManager.inspectEsp();
                                    mainHandler.post(() -> {
                                        currentEsp = st;
                                        renderStatusCard();
                                        renderThemeCards();
                                        setBusy(false, null);
                                        showFlashResultDialog(res);
                                    });
                                });
                            })
                            .setNegativeButton("取消", null)
                            .show();
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    setBusy(false, null);
                    showInfoDialog("读取文件失败", e.getMessage());
                });
            }
        });
    }

    private void showBootSettingsDialog() {
        if (currentEsp == null || !currentEsp.rootOk) {
            showInfoDialog("需要 Root 权限", "请先授权 Root 并点击「刷新状态」。");
            return;
        }
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(14), dp(22), dp(8));

        TextView l1 = makeFieldLabel("默认启动系统");
        Spinner spOs = new Spinner(this);
        String[] osVals = {"android", "macos"};
        String[] osLabels = {"Android (ColorOS 16)", "macOS"};
        spOs.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, osLabels));
        spOs.setSelection("macos".equalsIgnoreCase(currentEsp.defaultOs) ? 1 : 0);
        box.addView(l1);
        box.addView(spOs);

        TextView l2 = makeFieldLabel("自动启动倒计时");
        Spinner spTime = new Spinner(this);
        int[] timeVals = {-1, 3, 5, 10};
        String[] timeLabels = {"不倒计时 (-1，手动点选)", "3 秒", "5 秒", "10 秒"};
        spTime.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, timeLabels));
        int tSel = 0;
        for (int i = 0; i < timeVals.length; i++) if (timeVals[i] == currentEsp.timeoutSec) tSel = i;
        spTime.setSelection(tSel);
        box.addView(l2);
        box.addView(spTime);

        TextView l3 = makeFieldLabel("引导界面模式");
        Spinner spUi = new Spinner(this);
        String[] uiVals = {"picker", "oc-like"};
        String[] uiLabels = {"图形触控主题 (picker，自定义主题必选)", "黑苹果列表 (oc-like，无触控)"};
        spUi.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, uiLabels));
        spUi.setSelection("oc-like".equalsIgnoreCase(currentEsp.uiTheme) ? 1 : 0);
        box.addView(l3);
        box.addView(spUi);

        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("启动配置 (unixnu.toml)")
                .setView(box)
                .setPositiveButton("保存并校验", (d, w) -> {
                    String os = osVals[spOs.getSelectedItemPosition()];
                    int tm = timeVals[spTime.getSelectedItemPosition()];
                    String ui = uiVals[spUi.getSelectedItemPosition()];
                    setBusy(true, "正在保存 unixnu.toml...");
                    executor.execute(() -> {
                        EspManager.OpResult res = EspManager.updateBootSettings(this, currentEsp.tomlContent, os, tm, ui);
                        EspManager.EspStatus st = EspManager.inspectEsp();
                        mainHandler.post(() -> {
                            currentEsp = st;
                            renderStatusCard();
                            setBusy(false, null);
                            Toast.makeText(this, res.message, Toast.LENGTH_LONG).show();
                        });
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private String getInstalledAppVersion() {
        try {
            String vn = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            return vn == null ? "0.0.0" : vn;
        } catch (Exception e) {
            return "0.0.0";
        }
    }

    private void startOneClickSync() {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String repo = prefs.getString(KEY_REPO, DEFAULT_REPO);
        String token = prefs.getString(KEY_TOKEN, "");
        if (repo == null || repo.trim().isEmpty()) repo = DEFAULT_REPO;
        final String useRepo = repo.trim();
        final String useToken = token == null ? "" : token.trim();
        final List<ThemeItem> snapshot = new ArrayList<>(allThemes);
        final String appVer = getInstalledAppVersion();

        setBusy(true, "正在一键同步 " + useRepo + " ...");
        executor.execute(() -> {
            try {
                GitHubSync.SyncReport report = GitHubSync.syncAllLatest(
                        this, useRepo, useToken, snapshot, appVer,
                        msg -> setBusy(true, msg));
                List<ThemeItem> refreshed = loadAllThemes();
                mainHandler.post(() -> {
                    allThemes.clear();
                    allThemes.addAll(refreshed);
                    renderStatusCard();
                    renderThemeCards();
                    setBusy(false, null);
                    showSyncReportDialog(report);
                });
            } catch (Exception e) {
                mainHandler.post(() -> {
                    setBusy(false, null);
                    new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                            .setTitle("一键同步失败")
                            .setMessage(e.getMessage())
                            .setPositiveButton("重试", (d, w) -> startOneClickSync())
                            .setNeutralButton("仓库设置", (d, w) -> showGitHubRepoSettingsDialog())
                            .setNegativeButton("关闭", null)
                            .show();
                });
            }
        });
    }

    private void showSyncReportDialog(GitHubSync.SyncReport report) {
        StringBuilder sb = new StringBuilder();
        if (!report.updated.isEmpty()) {
            sb.append("已自动下载并覆盖更新 ").append(report.updated.size()).append(" 套主题：\n");
            for (String s : report.updated) sb.append("• ").append(s).append("\n");
        } else {
            sb.append("所有主题均已是云端最新版本");
            if (!report.latestBaseVersion.isEmpty()) {
                sb.append("（").append(report.latestBaseVersion).append("）");
            }
            sb.append("！\n");
        }
        if (!report.upToDate.isEmpty() && !report.updated.isEmpty()) {
            sb.append("\n跳过已是最新：").append(report.upToDate.size()).append(" 套\n");
        }
        if (!report.failed.isEmpty()) {
            sb.append("\n同步失败（").append(report.failed.size()).append("）：\n");
            for (String s : report.failed) sb.append("• ").append(s).append("\n");
        }
        if (report.newerAppTag != null && report.newerAppUrl != null) {
            sb.append("\n发现新版 App：").append(report.newerAppTag).append("，可点击下方按钮下载覆盖升级。");
        }

        AlertDialog.Builder b = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("一键同步完成")
                .setMessage(sb.toString().trim())
                .setNeutralButton("仓库设置", (d, w) -> showGitHubRepoSettingsDialog());
        if (report.newerAppTag != null && report.newerAppUrl != null) {
            final String url = report.newerAppUrl;
            b.setPositiveButton("下载新版 App", (d, w) -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) {}
            });
            b.setNegativeButton("知道了", null);
        } else {
            b.setPositiveButton("知道了", null);
        }
        b.show();
    }

    private void showGitHubRepoSettingsDialog() {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String savedRepo = prefs.getString(KEY_REPO, DEFAULT_REPO);
        String savedToken = prefs.getString(KEY_TOKEN, "");

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(14), dp(22), dp(8));

        TextView hint = new TextView(this);
        hint.setText("默认仓库 RUI-JACK/erhai-boot-themes 已公开，Token 留空即可一键直连同步！长按顶部「一键同步」按钮也可随时打开此设置。");
        hint.setTextColor(COL_SUBTEXT);
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        hint.setPadding(0, 0, 0, dp(10));
        box.addView(hint);

        box.addView(makeFieldLabel("GitHub 仓库 (owner/repo)"));
        EditText etRepo = new EditText(this);
        etRepo.setText(savedRepo);
        etRepo.setSingleLine(true);
        box.addView(etRepo);

        box.addView(makeFieldLabel("GitHub Token (公开仓库可留空)"));
        EditText etToken = new EditText(this);
        etToken.setText(savedToken);
        etToken.setSingleLine(true);
        etToken.setHint("留空直连公开仓库");
        etToken.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(etToken);

        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("GitHub 仓库设置")
                .setView(box)
                .setPositiveButton("保存并立即一键同步", (d, w) -> {
                    String repo = etRepo.getText().toString().trim();
                    String token = etToken.getText().toString().trim();
                    if (repo.isEmpty()) repo = DEFAULT_REPO;
                    prefs.edit().putString(KEY_REPO, repo).putString(KEY_TOKEN, token).apply();
                    startOneClickSync();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void confirmReboot() {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle("重启平板")
                .setMessage("确认立即重启平板以进入 UniXNU 启动界面？")
                .setPositiveButton("立即重启", (d, w) -> executor.execute(() -> {
                    EspManager.OpResult res = EspManager.rebootDevice();
                    if (!res.ok) {
                        mainHandler.post(() -> showInfoDialog("重启失败", res.message));
                    }
                }))
                .setNegativeButton("取消", null)
                .show();
    }

    private void showInfoDialog(String title, String msg) {
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(title)
                .setMessage(msg == null ? "未知错误" : msg)
                .setPositiveButton("知道了", null)
                .show();
    }

    private LinearLayout makeCard(int bgColor, int strokeColor, int radiusDp) {
        LinearLayout ll = new LinearLayout(this);
        ll.setOrientation(LinearLayout.VERTICAL);
        ll.setBackground(makeRounded(bgColor, strokeColor, radiusDp));
        return ll;
    }

    private GradientDrawable makeRounded(int bgColor, int strokeColor, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(bgColor);
        gd.setCornerRadius(dp(radiusDp));
        if (strokeColor != 0) gd.setStroke(dp(1), strokeColor);
        return gd;
    }

    private Button makeActionPill(String text, int bgColor, int textColor, View.OnClickListener onClick) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(textColor);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setSingleLine(true);
        b.setEllipsize(TextUtils.TruncateAt.END);
        b.setPadding(dp(10), 0, dp(10), 0);
        b.setMinHeight(dp(40));
        b.setMinimumHeight(dp(40));
        b.setStateListAnimator(null);
        GradientDrawable content = makeRounded(bgColor, 0, 12);
        RippleDrawable ripple = new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), content, content);
        b.setBackground(ripple);
        b.setOnClickListener(onClick);
        return b;
    }

    private TextView makeFieldLabel(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(COL_TEXT);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setPadding(0, dp(10), 0, dp(4));
        return tv;
    }

    private LinearLayout.LayoutParams lpWeight(float w, int l, int t, int r, int b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(40), w);
        lp.setMargins(dp(l), dp(t), dp(r), dp(b));
        return lp;
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private static String shortSha(String sha) {
        if (sha == null || sha.isEmpty()) return "未知";
        return sha.length() >= 12 ? sha.substring(0, 12) : sha;
    }

    private static byte[] readAllBytes(InputStream is) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }
}
