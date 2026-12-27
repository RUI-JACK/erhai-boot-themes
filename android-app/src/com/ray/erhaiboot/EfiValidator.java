package com.ray.erhaiboot;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

/**
 * Strict pre-flash PE32+ ARM64 EFI_APPLICATION & DarwinLoader binary validator.
 * Prevents bricking by rejecting truncated, corrupt, wrong-arch, or non-UniXNU files
 * before touching macos_esp.
 */
public final class EfiValidator {
    private static final int MIN_SIZE = 200 * 1024;       // 200 KB
    private static final int MAX_SIZE = 8 * 1024 * 1024;  // 8 MB

    public static final class ValidationResult {
        public final boolean ok;
        public final String error;
        public final String sha256;
        public final int size;
        public final int entryRva;

        private ValidationResult(boolean ok, String error, String sha256, int size, int entryRva) {
            this.ok = ok;
            this.error = error;
            this.sha256 = sha256;
            this.size = size;
            this.entryRva = entryRva;
        }
    }

    public static ValidationResult validate(byte[] data, String expectedSha256) {
        if (data == null || data.length < MIN_SIZE || data.length > MAX_SIZE) {
            return fail("文件大小异常（需在 200 KB ~ 8 MB 之间），当前: "
                    + (data == null ? 0 : data.length) + " B");
        }
        if (data[0] != 'M' || data[1] != 'Z') {
            return fail("缺少 MZ 头，不是合法的 EFI 文件");
        }
        int peOff = u32(data, 0x3C);
        if (peOff < 0x40 || peOff + 24 + 96 > data.length) {
            return fail("PE 头偏移越界");
        }
        if (data[peOff] != 'P' || data[peOff + 1] != 'E' || data[peOff + 2] != 0 || data[peOff + 3] != 0) {
            return fail("缺少 PE\\0\\0 签名");
        }
        int machine = u16(data, peOff + 4);
        if (machine != 0xAA64) {
            return fail(String.format("架构不匹配：期望 ARM64 (0xAA64)，实际 0x%04X", machine));
        }
        int optOff = peOff + 24;
        int magic = u16(data, optOff);
        if (magic != 0x020B) {
            return fail(String.format("非 PE32+ 格式 (0x%04X)", magic));
        }
        int entryRva = u32(data, optOff + 16);
        if (entryRva == 0) {
            return fail("入口地址 EntryPoint 为 0");
        }
        int subsystem = u16(data, optOff + 68);
        if (subsystem != 10) {
            return fail("非 EFI_APPLICATION (Subsystem=" + subsystem + ")");
        }
        if (!containsAsciiOrUtf16(data, "UniXNU")) {
            return fail("未检测到 UniXNU 特征标识");
        }
        if (!containsAsciiOrUtf16(data, "BOOT.BIN")) {
            return fail("未检测到 DarwinLoader (BOOT.BIN) 特征，拒绝刷入以防无法启动 macOS");
        }
        String sha = sha256Hex(data);
        if (expectedSha256 != null && !expectedSha256.isEmpty() && !sha.equalsIgnoreCase(expectedSha256)) {
            return fail("SHA-256 校验失败！\n期望: " + expectedSha256 + "\n实际: " + sha);
        }
        return new ValidationResult(true, null, sha, data.length, entryRva);
    }

    public static String sha256Hex(byte[] data) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(data);
            StringBuilder sb = new StringBuilder(64);
            for (byte b : digest) {
                sb.append(String.format("%02x", b & 0xFF));
            }
            return sb.toString();
        } catch (Exception e) {
            throw new RuntimeException(e);
        }
    }

    private static ValidationResult fail(String msg) {
        return new ValidationResult(false, msg, "", 0, 0);
    }

    private static int u16(byte[] b, int off) {
        return (b[off] & 0xFF) | ((b[off + 1] & 0xFF) << 8);
    }

    private static int u32(byte[] b, int off) {
        return (b[off] & 0xFF)
                | ((b[off + 1] & 0xFF) << 8)
                | ((b[off + 2] & 0xFF) << 16)
                | ((b[off + 3] & 0xFF) << 24);
    }

    private static boolean containsAsciiOrUtf16(byte[] hay, String needle) {
        byte[] asc = needle.getBytes(StandardCharsets.US_ASCII);
        if (indexOf(hay, asc) >= 0) return true;
        byte[] u16 = needle.getBytes(StandardCharsets.UTF_16LE);
        return indexOf(hay, u16) >= 0;
    }

    private static int indexOf(byte[] hay, byte[] pat) {
        int limit = hay.length - pat.length;
        outer:
        for (int i = 0; i <= limit; i++) {
            for (int j = 0; j < pat.length; j++) {
                if (hay[i + j] != pat[j]) continue outer;
            }
            return i;
        }
        return -1;
    }
}
