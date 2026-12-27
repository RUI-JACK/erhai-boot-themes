package com.ray.erhaiboot;

import android.content.Context;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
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

        public EspStatus(boolean rootOk, String error, String activeSha256, long activeSize,
                         String prevSha256, String tomlContent,
                         String defaultOs, int timeoutSec, String uiTheme) {
            this.rootOk = rootOk;
            this.error = error;
            this.activeSha256 = activeSha256;
            this.activeSize = activeSize;
            this.prevSha256 = prevSha256;
            this.tomlContent = tomlContent;
            this.defaultOs = defaultOs;
            this.timeoutSec = timeoutSec;
            this.uiTheme = uiTheme;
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
            return new EspStatus(false, err, "", 0, "", "", "android", -1, "picker");
        }

        String activeSha = "";
        long activeSize = 0;
        String prevSha = "";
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
            }
        }

        String tomlStr = toml.toString().trim();
        String defOs = parseTomlString(tomlStr, "default", "android");
        int timeout = parseTomlInt(tomlStr, "timeout", -1);
        String uiTheme = parseTomlString(tomlStr, "theme", "picker");

        return new EspStatus(true, null, activeSha, activeSize, prevSha, tomlStr, defOs, timeout, uiTheme);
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
