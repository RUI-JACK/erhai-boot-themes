package com.ray.erhaiboot;

import android.content.Context;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * GitHub Releases sync client for private/public erhai-boot-themes repository.
 * Supports Fine-Grained PAT (Contents: Read-only), safe redirect stripping of Authorization header
 * for objects.githubusercontent.com, automatic SHA256SUMS.txt verification, and preview fetching.
 */
public final class GitHubSync {
    public static final class RemoteRelease {
        public final String tagName;
        public final String title;
        public final String publishedAt;
        public final String efiName;
        public final long efiAssetId;
        public final long efiSize;
        public final long shaAssetId;
        public final String themeKey;

        public RemoteRelease(String tagName, String title, String publishedAt, String efiName,
                             long efiAssetId, long efiSize, long shaAssetId, String themeKey) {
            this.tagName = tagName;
            this.title = title;
            this.publishedAt = publishedAt;
            this.efiName = efiName;
            this.efiAssetId = efiAssetId;
            this.efiSize = efiSize;
            this.shaAssetId = shaAssetId;
            this.themeKey = themeKey;
        }
    }

    public static List<RemoteRelease> fetchReleases(String repoSlug, String token) throws Exception {
        String apiUrl = "https://api.github.com/repos/" + repoSlug.trim() + "/releases?per_page=30";
        byte[] body = httpGet(apiUrl, token, "application/vnd.github+json");
        JSONArray arr = new JSONArray(new String(body, StandardCharsets.UTF_8));
        List<RemoteRelease> out = new ArrayList<>();
        for (int i = 0; i < arr.length(); i++) {
            JSONObject rel = arr.getJSONObject(i);
            String tag = rel.optString("tag_name", "");
            String title = rel.optString("name", tag);
            String date = rel.optString("published_at", "");
            if (date.length() >= 10) date = date.substring(0, 10);

            JSONArray assets = rel.optJSONArray("assets");
            if (assets == null) continue;
            long efiId = -1;
            long efiSize = 0;
            String efiName = null;
            long shaId = -1;
            for (int j = 0; j < assets.length(); j++) {
                JSONObject a = assets.getJSONObject(j);
                String name = a.optString("name", "");
                if (name.endsWith(".efi")) {
                    efiId = a.optLong("id", -1);
                    efiSize = a.optLong("size", 0);
                    efiName = name;
                } else if (name.equalsIgnoreCase("SHA256SUMS.txt")) {
                    shaId = a.optLong("id", -1);
                }
            }
            if (efiId > 0 && efiName != null) {
                String themeKey = inferThemeKey(tag, efiName);
                out.add(new RemoteRelease(tag, title, date, efiName, efiId, efiSize, shaId, themeKey));
            }
        }
        return out;
    }

    public static ThemeItem downloadAndVerifyRelease(Context ctx, String repoSlug, String token, RemoteRelease rel)
            throws Exception {
        String expectedSha = null;
        if (rel.shaAssetId > 0) {
            try {
                String shaUrl = "https://api.github.com/repos/" + repoSlug.trim()
                        + "/releases/assets/" + rel.shaAssetId;
                byte[] shaBytes = httpGet(shaUrl, token, "application/octet-stream");
                expectedSha = parseSha256Sums(new String(shaBytes, StandardCharsets.UTF_8), rel.efiName);
            } catch (Exception ignored) {
                // Continue with PE32+ validation if SHA256SUMS.txt download fails
            }
        }

        String efiUrl = "https://api.github.com/repos/" + repoSlug.trim()
                + "/releases/assets/" + rel.efiAssetId;
        byte[] efiBytes = httpGet(efiUrl, token, "application/octet-stream");

        EfiValidator.ValidationResult vr = EfiValidator.validate(efiBytes, expectedSha);
        if (!vr.ok) {
            throw new IllegalStateException("云端 EFI 校验失败: " + vr.error);
        }

        File cloudDir = new File(ctx.getFilesDir(), "cloud_themes");
        if (!cloudDir.exists() && !cloudDir.mkdirs()) {
            throw new IllegalStateException("无法创建缓存目录");
        }
        String safeId = rel.tagName.replaceAll("[^A-Za-z0-9._-]+", "_");
        File efiFile = new File(cloudDir, safeId + ".efi");
        try (FileOutputStream fos = new FileOutputStream(efiFile)) {
            fos.write(efiBytes);
            fos.flush();
        }

        // Best-effort download of themes/<themeKey>/preview.png from repo contents API
        String previewPath = null;
        if (rel.themeKey != null && !rel.themeKey.isEmpty()) {
            try {
                String prevUrl = "https://api.github.com/repos/" + repoSlug.trim()
                        + "/contents/themes/" + rel.themeKey + "/preview.png";
                byte[] png = httpGet(prevUrl, token, "application/vnd.github.raw+json");
                if (png.length > 100 && png[0] == (byte) 0x89 && png[1] == 'P') {
                    File prevFile = new File(cloudDir, safeId + "_preview.png");
                    try (FileOutputStream fos = new FileOutputStream(prevFile)) {
                        fos.write(png);
                        fos.flush();
                    }
                    previewPath = prevFile.getAbsolutePath();
                }
            } catch (Exception ignored) {}
        }

        ThemeItem item = new ThemeItem(
                "cloud_" + safeId,
                rel.title.isEmpty() ? rel.tagName : rel.title,
                "GitHub 云端同步 · " + rel.publishedAt + " · " + (efiBytes.length / 1024) + " KB",
                rel.tagName,
                vr.sha256,
                "cloud",
                efiFile.getAbsolutePath(),
                previewPath
        );
        saveCloudMetadata(ctx, item);
        return item;
    }

    public static List<ThemeItem> loadCachedCloudThemes(Context ctx) {
        List<ThemeItem> list = new ArrayList<>();
        File metaFile = new File(ctx.getFilesDir(), "cloud_themes/index.json");
        if (!metaFile.isFile()) return list;
        try (FileInputStream fis = new FileInputStream(metaFile)) {
            byte[] buf = readStream(fis);
            JSONArray arr = new JSONArray(new String(buf, StandardCharsets.UTF_8));
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.getJSONObject(i);
                String efiPath = o.optString("efiPath", "");
                if (!new File(efiPath).isFile()) continue;
                String prev = o.optString("previewPath", "");
                if (!prev.isEmpty() && !new File(prev).isFile()) prev = null;
                list.add(new ThemeItem(
                        o.getString("id"),
                        o.getString("name"),
                        o.optString("subtitle", "GitHub 云端同步"),
                        o.optString("version", ""),
                        o.optString("sha256", ""),
                        "cloud",
                        efiPath,
                        prev == null || prev.isEmpty() ? null : prev
                ));
            }
        } catch (Exception ignored) {}
        return list;
    }

    private static void saveCloudMetadata(Context ctx, ThemeItem item) throws Exception {
        List<ThemeItem> existing = loadCachedCloudThemes(ctx);
        JSONArray arr = new JSONArray();
        boolean replaced = false;
        String newKey = inferThemeKey(item.version, new File(item.efiPath).getName());
        for (ThemeItem t : existing) {
            String oldKey = inferThemeKey(t.version, new File(t.efiPath).getName());
            boolean sameTheme = t.id.equals(item.id)
                    || (!newKey.isEmpty() && newKey.equalsIgnoreCase(oldKey));
            if (sameTheme) {
                if (!replaced) {
                    arr.put(toJson(item));
                    replaced = true;
                }
            } else {
                arr.put(toJson(t));
            }
        }
        if (!replaced) arr.put(toJson(item));
        File metaFile = new File(ctx.getFilesDir(), "cloud_themes/index.json");
        try (FileOutputStream fos = new FileOutputStream(metaFile)) {
            fos.write(arr.toString(2).getBytes(StandardCharsets.UTF_8));
            fos.flush();
        }
    }

    private static JSONObject toJson(ThemeItem t) throws Exception {
        JSONObject o = new JSONObject();
        o.put("id", t.id);
        o.put("name", t.name);
        o.put("subtitle", t.subtitle);
        o.put("version", t.version);
        o.put("sha256", t.sha256);
        o.put("efiPath", t.efiPath);
        o.put("previewPath", t.previewPath == null ? "" : t.previewPath);
        return o;
    }

    private static String inferThemeKey(String tag, String efiName) {
        Matcher m = Pattern.compile("UniXNU_([A-Za-z0-9_-]+)\\.efi", Pattern.CASE_INSENSITIVE).matcher(efiName);
        if (m.matches()) return m.group(1).toLowerCase();
        int dash = tag.lastIndexOf('-');
        if (dash > 0 && dash + 1 < tag.length()) return tag.substring(dash + 1).toLowerCase();
        return "";
    }

    private static String parseSha256Sums(String text, String fileName) {
        for (String line : text.split("\r?\n")) {
            line = line.trim();
            if (line.isEmpty() || line.startsWith("#")) continue;
            String[] parts = line.split("\\s+");
            if (parts.length >= 2 && parts[0].matches("[0-9a-fA-F]{64}")) {
                if (parts[1].equals(fileName) || parts[1].endsWith("/" + fileName)) {
                    return parts[0].toLowerCase();
                }
            }
        }
        return null;
    }

    private static byte[] httpGet(String urlStr, String token, String accept) throws Exception {
        String curUrl = urlStr;
        boolean sendAuth = (token != null && !token.trim().isEmpty());
        for (int hops = 0; hops < 5; hops++) {
            HttpURLConnection conn = (HttpURLConnection) new URL(curUrl).openConnection();
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(30000);
            conn.setRequestMethod("GET");
            conn.setRequestProperty("User-Agent", "ErhaiBootThemes/1.0");
            if (accept != null) conn.setRequestProperty("Accept", accept);
            if (sendAuth) {
                conn.setRequestProperty("Authorization", "Bearer " + token.trim());
                conn.setRequestProperty("X-GitHub-Api-Version", "2022-11-28");
            }
            int code = conn.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = conn.getHeaderField("Location");
                conn.disconnect();
                if (loc == null) throw new IllegalStateException("Redirect missing Location");
                // CRITICAL: Strip Authorization header when redirecting off api.github.com (e.g. to S3/Azure)!
                URL next = new URL(loc);
                if (!"api.github.com".equalsIgnoreCase(next.getHost())) {
                    sendAuth = false;
                    accept = null;
                }
                curUrl = loc;
                continue;
            }
            InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
            byte[] data = is != null ? readStream(is) : new byte[0];
            conn.disconnect();
            if (code < 200 || code >= 300) {
                String msg = new String(data, StandardCharsets.UTF_8);
                if (code == 401 || code == 403 || code == 404) {
                    throw new IllegalStateException("GitHub 请求被拒绝 (HTTP " + code
                            + ")：私有仓库请先填写只读 Fine-Grained Token。");
                }
                throw new IllegalStateException("GitHub HTTP " + code + ": " + msg);
            }
            return data;
        }
        throw new IllegalStateException("重定向次数过多");
    }

    private static byte[] readStream(InputStream is) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) >= 0) bos.write(buf, 0, n);
        return bos.toByteArray();
    }
}
