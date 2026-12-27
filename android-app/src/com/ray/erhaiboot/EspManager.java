package com.ray.erhaiboot;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;

import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Safe Root manager for /dev/block/by-name/macos_esp ONLY.
 * Never touches boot_a. Always backs up current UniXNU.efi to UniXNU.prev.efi before updating,
 * verifies SHA-256 readback, and restores UniXNU.prev.efi automatically on write mismatch.
 */
public final class EspManager {
    private static final String ESP_DEV = "/dev/block/by-name/macos_esp";
    private static final String MNT_DIR = "/data/local/tmp/erhai_theme_app_mnt";
    private static final String STAGE_EFI = "/data/local/tmp/erhai_stage.efi";
    private static final String STAGE_TOML = "/data/local/tmp/erhai_stage.toml";
    private static final String STAGE_BG = "/data/local/tmp/erhai_stage_bg.ebg";

    public static final int WALLPAPER_W = 1696;
    public static final int WALLPAPER_H = 1200;

    public static final class EspStatus {
        public final boolean rootOk;
        public final String error;
        public final String activeSha256;
        public final long activeSize;
        public final String prevSha256;
        public final String tomlContent;
        public final String defaultOs;
        public final int timeoutSec;
        public final String uiTheme;
        public final boolean hasNeonWallpaper;
        public final long neonWallpaperSize;

        public EspStatus(boolean rootOk, String error, String activeSha256, long activeSize,
                         String prevSha256, String tomlContent,
                         String defaultOs, int timeoutSec, String uiTheme,
                         boolean hasNeonWallpaper, long neonWallpaperSize) {
            this.rootOk = rootOk;
            this.error = error;
            this.activeSha256 = activeSha256;
            this.activeSize = activeSize;
            this.prevSha256 = prevSha256;
            this.tomlContent = tomlContent;
            this.defaultOs = defaultOs;
            this.timeoutSec = timeoutSec;
            this.uiTheme = uiTheme;
            this.hasNeonWallpaper = hasNeonWallpaper;
            this.neonWallpaperSize = neonWallpaperSize;
        }
    }

    public static final class OpResult {
        public final boolean ok;
        public final String message;

        public OpResult(boolean ok, String message) {
            this.ok = ok;
            this.message = message;
        }
    }

    private static final class ShellResult {
        final int code;
        final String stdout;
        final String stderr;

        ShellResult(int code, String stdout, String stderr) {
            this.code = code;
            this.stdout = stdout;
            this.stderr = stderr;
        }
    }

    private static ShellResult runSuScript(String script) {
        Process proc = null;
        try {
            proc = new ProcessBuilder("su").start();
            try (OutputStream os = proc.getOutputStream()) {
                os.write((script + "\nexit\n").getBytes(StandardCharsets.UTF_8));
                os.flush();
            }
            String out = readAll(proc.getInputStream());
            String err = readAll(proc.getErrorStream());
            int code = proc.waitFor();
            return new ShellResult(code, out, err);
        } catch (Exception e) {
            return new ShellResult(-1, "", e.getMessage() == null ? e.toString() : e.getMessage());
        } finally {
            if (proc != null) proc.destroy();
        }
    }

    private static String readAll(InputStream is) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toString("UTF-8");
    }

    public static EspStatus inspectEsp() {
        String script =
                "set -eu\n" +
                "MNT='" + MNT_DIR + "'\n" +
                "DEV='" + ESP_DEV + "'\n" +
                "if [ ! -e \"$DEV\" ]; then echo 'ERR_NO_ESP'; exit 10; fi\n" +
                "mkdir -p \"$MNT\"\n" +
                "if mount | grep -q \"$MNT\"; then umount \"$MNT\"; fi\n" +
                "mount -t vfat -o ro \"$DEV\" \"$MNT\"\n" +
                "D=\"$MNT/EFI/UniXNU\"\n" +
                "if [ -f \"$D/UniXNU.efi\" ]; then\n" +
                "  echo \"ACTIVE_SHA=$(sha256sum \"$D/UniXNU.efi\" | cut -d' ' -f1)\"\n" +
                "  echo \"ACTIVE_SIZE=$(wc -c < \"$D/UniXNU.efi\" | tr -d ' ')\"\n" +
                "else\n" +
                "  echo 'ACTIVE_SHA='\n" +
                "  echo 'ACTIVE_SIZE=0'\n" +
                "fi\n" +
                "if [ -f \"$D/UniXNU.prev.efi\" ]; then\n" +
                "  echo \"PREV_SHA=$(sha256sum \"$D/UniXNU.prev.efi\" | cut -d' ' -f1)\"\n" +
                "else\n" +
                "  echo 'PREV_SHA='\n" +
                "fi\n" +
                "if [ -f \"$D/neon_bg.ebg\" ]; then\n" +
                "  echo \"NEON_BG_SIZE=$(wc -c < \"$D/neon_bg.ebg\" | tr -d ' ')\"\n" +
                "else\n" +
                "  echo 'NEON_BG_SIZE=0'\n" +
                "fi\n" +
                "echo '---TOML_BEGIN---'\n" +
                "if [ -f \"$D/unixnu.toml\" ]; then cat \"$D/unixnu.toml\"; fi\n" +
                "echo ''\n" +
                "echo '---TOML_END---'\n" +
                "umount \"$MNT\"\n" +
                "rmdir \"$MNT\" 2>/dev/null || true\n";

        ShellResult res = runSuScript(script);
        if (res.code != 0) {
            String err = res.stderr.trim().isEmpty() ? res.stdout.trim() : res.stderr.trim();
            if (err.isEmpty()) err = "未获得 KernelSU Root 权限（请在 KernelSU 中授权本应用）";
            return new EspStatus(false, err, "", 0, "", "", "android", -1, "picker", false, 0);
        }

        String activeSha = "";
        long activeSize = 0;
        String prevSha = "";
        long neonBgSize = 0;
        StringBuilder toml = new StringBuilder();
        boolean inToml = false;

        for (String line : res.stdout.split("\r?\n")) {
            if (line.equals("---TOML_BEGIN---")) { inToml = true; continue; }
            if (line.equals("---TOML_END---")) { inToml = false; continue; }
            if (inToml) {
                toml.append(line).append("\n");
            } else if (line.startsWith("ACTIVE_SHA=")) {
                activeSha = line.substring("ACTIVE_SHA=".length()).trim().toLowerCase();
            } else if (line.startsWith("ACTIVE_SIZE=")) {
                try { activeSize = Long.parseLong(line.substring("ACTIVE_SIZE=".length()).trim()); } catch (Exception ignored) {}
            } else if (line.startsWith("PREV_SHA=")) {
                prevSha = line.substring("PREV_SHA=".length()).trim().toLowerCase();
            } else if (line.startsWith("NEON_BG_SIZE=")) {
                try { neonBgSize = Long.parseLong(line.substring("NEON_BG_SIZE=".length()).trim()); } catch (Exception ignored) {}
            }
        }

        String tomlStr = toml.toString().trim();
        String defOs = parseTomlString(tomlStr, "default", "android");
        int timeout = parseTomlInt(tomlStr, "timeout", -1);
        String uiTheme = parseTomlString(tomlStr, "theme", "picker");

        return new EspStatus(true, null, activeSha, activeSize, prevSha, tomlStr,
                defOs, timeout, uiTheme, neonBgSize > 16, neonBgSize);
    }

    public static OpResult flashEfi(Context ctx, byte[] efiBytes, String expectedSha256, boolean ensurePickerTheme) {
        EfiValidator.ValidationResult vr = EfiValidator.validate(efiBytes, expectedSha256);
        if (!vr.ok) {
            return new OpResult(false, "安全校验拦截：" + vr.error);
        }

        File tmp = new File(ctx.getCacheDir(), "stage_unixnu.efi");
        try (FileOutputStream fos = new FileOutputStream(tmp)) {
            fos.write(efiBytes);
            fos.flush();
        } catch (Exception e) {
            return new OpResult(false, "写入本地缓存失败: " + e.getMessage());
        }

        String ensurePickerCmd = ensurePickerTheme
                ? "if [ -f \"$D/unixnu.toml\" ]; then\n" +
                  "  if grep -q '^theme[[:space:]]*=' \"$D/unixnu.toml\"; then\n" +
                  "    sed -i 's/^theme[[:space:]]*=.*/theme = \"picker\"/' \"$D/unixnu.toml\"\n" +
                  "  fi\n" +
                  "fi\n"
                : "";

        String script =
                "set -eu\n" +
                "SRC='" + tmp.getAbsolutePath() + "'\n" +
                "STAGE='" + STAGE_EFI + "'\n" +
                "MNT='" + MNT_DIR + "'\n" +
                "DEV='" + ESP_DEV + "'\n" +
                "EXP='" + vr.sha256 + "'\n" +
                "cp \"$SRC\" \"$STAGE\"\n" +
                "STAGE_SHA=$(sha256sum \"$STAGE\" | cut -d' ' -f1)\n" +
                "if [ \"$STAGE_SHA\" != \"$EXP\" ]; then rm -f \"$STAGE\"; echo 'ERR_STAGE_SHA'; exit 20; fi\n" +
                "mkdir -p \"$MNT\"\n" +
                "if mount | grep -q \"$MNT\"; then umount \"$MNT\"; fi\n" +
                "mount -t vfat -o rw \"$DEV\" \"$MNT\"\n" +
                "D=\"$MNT/EFI/UniXNU\"\n" +
                "if [ ! -f \"$D/UniXNU.efi\" ]; then umount \"$MNT\"; rm -f \"$STAGE\"; echo 'ERR_NO_UNIXNU'; exit 21; fi\n" +
                "CUR_SHA=$(sha256sum \"$D/UniXNU.efi\" | cut -d' ' -f1)\n" +
                "if [ \"$CUR_SHA\" != \"$EXP\" ]; then\n" +
                "  cp \"$D/UniXNU.efi\" \"$D/UniXNU.prev.efi\"\n" +
                "fi\n" +
                "cp \"$STAGE\" \"$D/UniXNU.efi\"\n" +
                ensurePickerCmd +
                "sync\n" +
                "GOT_SHA=$(sha256sum \"$D/UniXNU.efi\" | cut -d' ' -f1)\n" +
                "if [ \"$GOT_SHA\" != \"$EXP\" ]; then\n" +
                "  if [ -f \"$D/UniXNU.prev.efi\" ]; then cp \"$D/UniXNU.prev.efi\" \"$D/UniXNU.efi\"; sync; fi\n" +
                "  umount \"$MNT\"\n" +
                "  rm -f \"$STAGE\"\n" +
                "  echo \"ERR_READBACK_MISMATCH:$GOT_SHA\"\n" +
                "  exit 22\n" +
                "fi\n" +
                "umount \"$MNT\"\n" +
                "rmdir \"$MNT\" 2>/dev/null || true\n" +
                "rm -f \"$STAGE\"\n" +
                "echo \"FLASH_OK:$GOT_SHA\"\n";

        ShellResult res = runSuScript(script);
        //noinspection ResultOfMethodCallIgnored
        tmp.delete();

        if (res.code != 0 || !res.stdout.contains("FLASH_OK:" + vr.sha256)) {
            String detail = (res.stdout + "\n" + res.stderr).trim();
            return new OpResult(false, "写入 ESP 失败（已保持安全状态）：\n" + detail);
        }
        return new OpResult(true, "刷入成功且 SHA-256 回读完全一致！\n上一版已自动留存为 UniXNU.prev.efi。\nSHA-256: "
                + vr.sha256.substring(0, 16) + "...");
    }

    public static OpResult updateBootSettings(Context ctx, String currentToml, String defaultOs, int timeoutSec, String uiTheme) {
        if (currentToml == null || !currentToml.contains("[[entry]]")) {
            return new OpResult(false, "当前 unixnu.toml 内容不完整，拒绝修改");
        }
        String updated = replaceTomlLine(currentToml, "default", "\"" + defaultOs + "\"", "[boot]");
        updated = replaceTomlLine(updated, "timeout", String.valueOf(timeoutSec), "[boot]");
        updated = replaceTomlLine(updated, "theme", "\"" + uiTheme + "\"", "[ui]");
        if (!updated.endsWith("\n")) updated += "\n";

        byte[] bytes = updated.getBytes(StandardCharsets.UTF_8);
        String expSha = EfiValidator.sha256Hex(bytes);

        File tmp = new File(ctx.getCacheDir(), "stage_unixnu.toml");
        try (FileOutputStream fos = new FileOutputStream(tmp)) {
            fos.write(bytes);
            fos.flush();
        } catch (Exception e) {
            return new OpResult(false, "写入临时配置失败: " + e.getMessage());
        }

        String script =
                "set -eu\n" +
                "SRC='" + tmp.getAbsolutePath() + "'\n" +
                "STAGE='" + STAGE_TOML + "'\n" +
                "MNT='" + MNT_DIR + "'\n" +
                "DEV='" + ESP_DEV + "'\n" +
                "EXP='" + expSha + "'\n" +
                "cp \"$SRC\" \"$STAGE\"\n" +
                "mkdir -p \"$MNT\"\n" +
                "if mount | grep -q \"$MNT\"; then umount \"$MNT\"; fi\n" +
                "mount -t vfat -o rw \"$DEV\" \"$MNT\"\n" +
                "cp \"$STAGE\" \"$MNT/EFI/UniXNU/unixnu.toml\"\n" +
                "sync\n" +
                "GOT=$(sha256sum \"$MNT/EFI/UniXNU/unixnu.toml\" | cut -d' ' -f1)\n" +
                "umount \"$MNT\"\n" +
                "rmdir \"$MNT\" 2>/dev/null || true\n" +
                "rm -f \"$STAGE\"\n" +
                "if [ \"$GOT\" != \"$EXP\" ]; then echo 'ERR_TOML_SHA'; exit 30; fi\n" +
                "echo 'TOML_OK'\n";

        ShellResult res = runSuScript(script);
        //noinspection ResultOfMethodCallIgnored
        tmp.delete();

        if (res.code != 0 || !res.stdout.contains("TOML_OK")) {
            return new OpResult(false, "保存 unixnu.toml 失败:\n" + (res.stdout + "\n" + res.stderr).trim());
        }
        return new OpResult(true, "启动配置已保存并校验通过！");
    }

    public static OpResult writeNeonWallpaper(Context ctx, Bitmap srcBitmap) {
        if (srcBitmap == null || srcBitmap.getWidth() < 64 || srcBitmap.getHeight() < 64) {
            return new OpResult(false, "图片无效或分辨率过低");
        }

        // Aspect-fill crop to exact 1696x1200 (1:2 of 3392x2400) with portrait/subject-friendly vertical bias (0.42)
        int sw = srcBitmap.getWidth();
        int sh = srcBitmap.getHeight();
        float targetAspect = (float) WALLPAPER_W / (float) WALLPAPER_H;
        float srcAspect = (float) sw / (float) sh;
        int cropW, cropH, cropX, cropY;
        if (srcAspect > targetAspect) {
            cropH = sh;
            cropW = Math.round(sh * targetAspect);
            cropX = Math.max(0, (sw - cropW) / 2);
            cropY = 0;
        } else {
            cropW = sw;
            cropH = Math.round(sw / targetAspect);
            cropX = 0;
            cropY = Math.max(0, Math.round((sh - cropH) * 0.42f));
        }

        Bitmap scaled = Bitmap.createBitmap(WALLPAPER_W, WALLPAPER_H, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(scaled);
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG | Paint.DITHER_FLAG);
        canvas.drawBitmap(srcBitmap, new Rect(cropX, cropY, cropX + cropW, cropY + cropH),
                new Rect(0, 0, WALLPAPER_W, WALLPAPER_H), paint);

        File tmp = new File(ctx.getCacheDir(), "stage_neon_bg.ebg");
        String expSha;
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] hdr = new byte[16];
            hdr[0] = 'E'; hdr[1] = 'B'; hdr[2] = 'G'; hdr[3] = '1';
            putLe32(hdr, 4, WALLPAPER_W);
            putLe32(hdr, 8, WALLPAPER_H);
            putLe32(hdr, 12, 1);

            int[] rowPixels = new int[WALLPAPER_W];
            byte[] rowBgr = new byte[WALLPAPER_W * 3];
            try (BufferedOutputStream bos = new BufferedOutputStream(new FileOutputStream(tmp), 65536)) {
                bos.write(hdr);
                md.update(hdr);
                for (int y = 0; y < WALLPAPER_H; y++) {
                    scaled.getPixels(rowPixels, 0, WALLPAPER_W, 0, y, WALLPAPER_W, 1);
                    int o = 0;
                    for (int x = 0; x < WALLPAPER_W; x++) {
                        int argb = rowPixels[x];
                        rowBgr[o++] = (byte) (argb & 0xFF);         // B
                        rowBgr[o++] = (byte) ((argb >> 8) & 0xFF);  // G
                        rowBgr[o++] = (byte) ((argb >> 16) & 0xFF); // R
                    }
                    bos.write(rowBgr);
                    md.update(rowBgr);
                }
                bos.flush();
            }
            expSha = toHex(md.digest());

            // Save 848x600 preview thumbnail for Neon theme card
            Bitmap thumb = Bitmap.createScaledBitmap(scaled, 848, 600, true);
            File thumbFile = new File(ctx.getFilesDir(), "neon_custom_preview.png");
            try (FileOutputStream tfos = new FileOutputStream(thumbFile)) {
                thumb.compress(Bitmap.CompressFormat.PNG, 90, tfos);
                tfos.flush();
            }
            thumb.recycle();
        } catch (Exception e) {
            scaled.recycle();
            //noinspection ResultOfMethodCallIgnored
            tmp.delete();
            return new OpResult(false, "编码壁纸失败: " + e.getMessage());
        }
        scaled.recycle();

        String script =
                "set -eu\n" +
                "SRC='" + tmp.getAbsolutePath() + "'\n" +
                "STAGE='" + STAGE_BG + "'\n" +
                "MNT='" + MNT_DIR + "'\n" +
                "DEV='" + ESP_DEV + "'\n" +
                "EXP='" + expSha + "'\n" +
                "cp \"$SRC\" \"$STAGE\"\n" +
                "mkdir -p \"$MNT\"\n" +
                "if mount | grep -q \"$MNT\"; then umount \"$MNT\"; fi\n" +
                "mount -t vfat -o rw \"$DEV\" \"$MNT\"\n" +
                "cp \"$STAGE\" \"$MNT/EFI/UniXNU/neon_bg.ebg\"\n" +
                "sync\n" +
                "GOT=$(sha256sum \"$MNT/EFI/UniXNU/neon_bg.ebg\" | cut -d' ' -f1)\n" +
                "umount \"$MNT\"\n" +
                "rmdir \"$MNT\" 2>/dev/null || true\n" +
                "rm -f \"$STAGE\"\n" +
                "if [ \"$GOT\" != \"$EXP\" ]; then echo 'ERR_BG_SHA'; exit 40; fi\n" +
                "echo 'BG_OK'\n";

        ShellResult res = runSuScript(script);
        //noinspection ResultOfMethodCallIgnored
        tmp.delete();

        if (res.code != 0 || !res.stdout.contains("BG_OK")) {
            return new OpResult(false, "写入壁纸到 macos_esp 失败:\n" + (res.stdout + "\n" + res.stderr).trim());
        }
        return new OpResult(true, "自定义 3K 壁纸已写入 macos_esp（1696×1200 24-bit 校验通过）！\n应用 Neon 主题后重启即可生效。");
    }

    public static OpResult clearNeonWallpaper(Context ctx) {
        String script =
                "set -eu\n" +
                "MNT='" + MNT_DIR + "'\n" +
                "DEV='" + ESP_DEV + "'\n" +
                "mkdir -p \"$MNT\"\n" +
                "if mount | grep -q \"$MNT\"; then umount \"$MNT\"; fi\n" +
                "mount -t vfat -o rw \"$DEV\" \"$MNT\"\n" +
                "rm -f \"$MNT/EFI/UniXNU/neon_bg.ebg\"\n" +
                "sync\n" +
                "umount \"$MNT\"\n" +
                "rmdir \"$MNT\" 2>/dev/null || true\n" +
                "echo 'BG_CLEARED'\n";
        ShellResult res = runSuScript(script);
        File thumbFile = new File(ctx.getFilesDir(), "neon_custom_preview.png");
        //noinspection ResultOfMethodCallIgnored
        thumbFile.delete();
        if (res.code != 0 || !res.stdout.contains("BG_CLEARED")) {
            return new OpResult(false, "清除自定义壁纸失败:\n" + (res.stdout + "\n" + res.stderr).trim());
        }
        return new OpResult(true, "已清除自定义壁纸，Neon 主题将恢复默认合成波落日背景。");
    }

    private static void putLe32(byte[] buf, int off, int v) {
        buf[off] = (byte) (v & 0xFF);
        buf[off + 1] = (byte) ((v >> 8) & 0xFF);
        buf[off + 2] = (byte) ((v >> 16) & 0xFF);
        buf[off + 3] = (byte) ((v >> 24) & 0xFF);
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(Character.forDigit((b >> 4) & 0xF, 16));
            sb.append(Character.forDigit(b & 0xF, 16));
        }
        return sb.toString();
    }

    public static OpResult rebootDevice() {
        ShellResult res = runSuScript("sync\nsvc power reboot || reboot\n");
        if (res.code != 0) {
            return new OpResult(false, "重启失败: " + res.stderr.trim());
        }
        return new OpResult(true, "正在重启...");
    }

    private static String parseTomlString(String toml, String key, String fallback) {
        Matcher m = Pattern.compile("(?m)^\\s*" + Pattern.quote(key) + "\\s*=\\s*\"([^\"]+)\"").matcher(toml);
        return m.find() ? m.group(1) : fallback;
    }

    private static int parseTomlInt(String toml, String key, int fallback) {
        Matcher m = Pattern.compile("(?m)^\\s*" + Pattern.quote(key) + "\\s*=\\s*(-?\\d+)").matcher(toml);
        if (m.find()) {
            try { return Integer.parseInt(m.group(1)); } catch (Exception ignored) {}
        }
        return fallback;
    }

    private static String replaceTomlLine(String toml, String key, String valueLiteral, String sectionHeader) {
        Pattern p = Pattern.compile("(?m)^(\\s*" + Pattern.quote(key) + "\\s*=\\s*).*$");
        Matcher m = p.matcher(toml);
        if (m.find()) {
            return m.replaceFirst("$1" + Matcher.quoteReplacement(valueLiteral));
        }
        int secIdx = toml.indexOf(sectionHeader);
        if (secIdx >= 0) {
            int nl = toml.indexOf('\n', secIdx);
            if (nl >= 0) {
                return toml.substring(0, nl + 1) + key + " = " + valueLiteral + "\n" + toml.substring(nl + 1);
            }
        }
        return toml + "\n" + sectionHeader + "\n" + key + " = " + valueLiteral + "\n";
    }
}
