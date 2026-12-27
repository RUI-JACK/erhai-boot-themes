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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * One-click GitHub Releases sync client for erhai-boot-themes (public or private).
 * Automatically discovers the latest release per theme, downloads only new/updated EFIs + previews,
 * strictly validates PE32+ ARM64 / DarwinLoader / SHA-256, and atomically overwrites older cached files in place.
 */
public final class GitHubSync {
    public interface ProgressListener {
        void onProgress(String message);
    }

    public static final class RemoteRelease {
        public final String tagName;
        public final String title;
        public final String publishedAt;
        public final String efiName;
        public final long efiAssetId;
        public final long efiSize;
        public final String efiDigestSha256;
        public final long shaAssetId;
        public final long previewAssetId;
        public final String themeKey;

        public RemoteRelease(String tagName, String title, String publishedAt, String efiName,
                             long efiAssetId, long efiSize, String efiDigestSha256,
                             long shaAssetId, long previewAssetId, String themeKey) {
            this.tagName = tagName;
            this.title = title;
            this.publishedAt = publishedAt;
            this.efiName = efiName;
            this.efiAssetId = efiAssetId;
            this.efiSize = efiSize;
            this.efiDigestSha256 = efiDigestSha256;
            this.shaAssetId = shaAssetId;
            this.previewAssetId = previewAssetId;
            this.themeKey = themeKey;
        }
    }

    public static final class SyncReport {
        public final List<String> updated = new ArrayList<>();
        public final List<String> upToDate = new ArrayList<>();
        public final List<String> failed = new ArrayList<>();
        public String latestBaseVersion = "";
        public String newerAppTag = null;
        public String newerAppUrl = null;
    }

    public static SyncReport syncAllLatest(Context ctx, String repoSlug, String token,
                                           List<ThemeItem> currentThemes, String installedAppVersion,
                                           ProgressListener listener) throws Exception {
        if (listener != null) listener.onProgress("正在连接 GitHub 检查 " + repoSlug + " 最新版本...");
        String apiUrl = "https://api.github.com/repos/" + repoSlug.trim() + "/releases?per_page=50";
        byte[] body = httpGet(apiUrl, token, "application/vnd.github+json");
        JSONArray arr = new JSONArray(new String(body, StandardCharsets.UTF_8));

        Map<String, RemoteRelease> latestByKey = new LinkedHashMap<>();
        String globalMaxBase = "";
        String bestAppTag = null;
        String bestAppUrl = null;

        for (int i = 0; i < arr.length(); i++) {
            JSONObject rel = arr.getJSONObject(i);
            if (rel.optBoolean("draft", false)) continue;
            String tag = rel.optString("tag_name", "");
            String title = rel.optString("name", tag);
            String htmlUrl = rel.optString("html_url", "");
            String date = rel.optString("published_at", "");
            if (date.length() >= 10) date = date.substring(0, 10);

            JSONArray assets = rel.optJSONArray("assets");
            if (assets == null) continue;

            long efiId = -1;
            long efiSize = 0;
            String efiName = null;
            String efiDigest = "";
            long shaId = -1;
            long previewId = -1;
            boolean hasApk = false;

            for (int j = 0; j < assets.length(); j++) {
                JSONObject a = assets.getJSONObject(j);
                String name = a.optString("name", "");
                if (name.endsWith(".efi")) {
                    efiId = a.optLong("id", -1);
                    efiSize = a.optLong("size", 0);
                    efiName = name;
                    String dg = a.optString("digest", "");
                    if (dg.startsWith("sha256:")) efiDigest = dg.substring(7).toLowerCase();
                } else if (name.equalsIgnoreCase("SHA256SUMS.txt")) {
                    shaId = a.optLong("id", -1);
                } else if (name.equalsIgnoreCase("preview.png")) {
                    previewId = a.optLong("id", -1);
                } else if (name.endsWith(".apk")) {
                    hasApk = true;
                }
            }

            if (hasApk && tag.toLowerCase().startsWith("app-")) {
                if (bestAppTag == null || compareSemver(tag, bestAppTag) > 0) {
                    bestAppTag = tag;
                    bestAppUrl = htmlUrl;
                }
                continue;
            }

            if (efiId > 0 && efiName != null) {
                String themeKey = inferThemeKey(tag, efiName);
                if (themeKey.isEmpty()) themeKey = tag.toLowerCase();
                RemoteRelease rr = new RemoteRelease(tag, title, date, efiName, efiId, efiSize,
                        efiDigest, shaId, previewId, themeKey);
                RemoteRelease prev = latestByKey.get(themeKey);
                if (prev == null || compareSemver(rr.tagName, prev.tagName) > 0) {
                    latestByKey.put(themeKey, rr);
                }
                if (compareSemver(tag, globalMaxBase) > 0) {
                    globalMaxBase = extractBaseVer(tag);
                }
            }
        }

        // Index current local themes by themeKey
        Map<String, ThemeItem> localByKey = new LinkedHashMap<>();
        String maxLocalBase = "";
        if (currentThemes != null) {
            for (ThemeItem t : currentThemes) {
                if ("stock".equals(t.sourceType)) continue;
                String k = extractLocalKey(t);
                if (!k.isEmpty()) {
                    ThemeItem prev = localByKey.get(k);
                    if (prev == null || compareSemver(t.version, prev.version) > 0) {
                        localByKey.put(k, t);
                    }
                }
                if (compareSemver(t.version, maxLocalBase) > 0) {
                    maxLocalBase = extractBaseVer(t.version);
                }
            }
        }

        String minAcceptableBase = compareSemver(globalMaxBase, maxLocalBase) >= 0 ? globalMaxBase : maxLocalBase;

        SyncReport report = new SyncReport();
        report.latestBaseVersion = globalMaxBase;
        if (bestAppTag != null && installedAppVersion != null
                && compareSemver(bestAppTag, installedAppVersion) > 0) {
            report.newerAppTag = bestAppTag;
            report.newerAppUrl = bestAppUrl;
        }

        List<RemoteRelease> toDownload = new ArrayList<>();
        for (RemoteRelease r : latestByKey.values()) {
            // Never pull an outdated base version older than our newest known base (e.g. v0.17.0 on v1.0.0)
            if (!minAcceptableBase.isEmpty() && compareSemver(r.tagName, minAcceptableBase) < 0) {
                continue;
            }
            ThemeItem local = localByKey.get(r.themeKey);
            if (local == null) {
                toDownload.add(r);
                continue;
            }
            int cmp = compareSemver(r.tagName, local.version);
            if (cmp > 0) {
                toDownload.add(r);
            } else if (cmp == 0) {
                if (!r.efiDigestSha256.isEmpty() && !local.sha256.isEmpty()
                        && !r.efiDigestSha256.equalsIgnoreCase(local.sha256)) {
                    toDownload.add(r);
                } else {
                    report.upToDate.add(r.tagName);
                }
            } else {
                report.upToDate.add(local.version + " (" + r.themeKey + ")");
            }
        }

        int total = toDownload.size();
        for (int i = 0; i < total; i++) {
            RemoteRelease r = toDownload.get(i);
            if (listener != null) {
                listener.onProgress("正在一键同步 (" + (i + 1) + "/" + total + ")：" + r.tagName + " ...");
            }
            try {
                downloadAndVerifyRelease(ctx, repoSlug, token, r);
                report.updated.add(r.tagName);
            } catch (Exception e) {
                report.failed.add(r.tagName + "：" + e.getMessage());
            }
        }

        return report;
    }

    public static ThemeItem downloadAndVerifyRelease(Context ctx, String repoSlug, String token, RemoteRelease rel)
            throws Exception {
        String expectedSha = rel.efiDigestSha256.isEmpty() ? null : rel.efiDigestSha256;
        if (expectedSha == null && rel.shaAssetId > 0) {
            try {
                String shaUrl = "https://api.github.com/repos/" + repoSlug.trim()
                        + "/releases/assets/" + rel.shaAssetId;
                byte[] shaBytes = httpGet(shaUrl, token, "application/octet-stream");
                expectedSha = parseSha256Sums(new String(shaBytes, StandardCharsets.UTF_8), rel.efiName);
            } catch (Exception ignored) {}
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

        // Store by themeKey so newer versions atomically overwrite older cached files in place (zero orphan bloat!)
        String safeKey = (rel.themeKey != null && !rel.themeKey.isEmpty() ? rel.themeKey : rel.tagName)
                .replaceAll("[^A-Za-z0-9._-]+", "_").toLowerCase();
        File efiFile = new File(cloudDir, safeKey + ".efi");
        writeAtomic(efiFile, efiBytes);

        // Best-effort download of preview.png (prefer Release asset, fall back to repo contents API)
        String previewPath = null;
        byte[] png = null;
        if (rel.previewAssetId > 0) {
            try {
                String pUrl = "https://api.github.com/repos/" + repoSlug.trim()
                        + "/releases/assets/" + rel.previewAssetId;
                png = httpGet(pUrl, token, "application/octet-stream");
            } catch (Exception ignored) {}
        }
        if (png == null && rel.themeKey != null && !rel.themeKey.isEmpty()) {
            try {
                String prevUrl = "https://api.github.com/repos/" + repoSlug.trim()
                        + "/contents/themes/" + rel.themeKey + "/preview.png";
                png = httpGet(prevUrl, token, "application/vnd.github.raw+json");
            } catch (Exception ignored) {}
        }
        if (png != null && png.length > 100 && png[0] == (byte) 0x89 && png[1] == 'P') {
            File prevFile = new File(cloudDir, safeKey + "_preview.png");
            writeAtomic(prevFile, png);
            previewPath = prevFile.getAbsolutePath();
        } else {
            File existingPrev = new File(cloudDir, safeKey + "_preview.png");
            if (existingPrev.isFile()) previewPath = existingPrev.getAbsolutePath();
        }

        String cleanName = rel.title;
        int dot = cleanName.indexOf('·');
        if (dot >= 0 && dot + 1 < cleanName.length()) {
            cleanName = cleanName.substring(dot + 1).trim();
        }
        if (cleanName.isEmpty()) cleanName = rel.tagName;

        ThemeItem item = new ThemeItem(
                "cloud_" + safeKey,
                cleanName,
                "GitHub 云端同步 · " + rel.publishedAt + " · " + (efiBytes.length / 1024) + " KB",
                rel.tagName,
                vr.sha256,
                "cloud",
                efiFile.getAbsolutePath(),
                previewPath
        );
        saveCloudMetadata(ctx, item, safeKey);
        return item;
    }

    private static void writeAtomic(File dst, byte[] data) throws Exception {
        File tmp = new File(dst.getParentFile(), dst.getName() + ".tmp");
        try (FileOutputStream fos = new FileOutputStream(tmp)) {
            fos.write(data);
            fos.flush();
            fos.getFD().sync();
        }
        if (!tmp.renameTo(dst)) {
            // Fallback direct overwrite if rename across same dir fails on some FS
            try (FileOutputStream fos = new FileOutputStream(dst)) {
                fos.write(data);
                fos.flush();
                fos.getFD().sync();
            }
            //noinspection ResultOfMethodCallIgnored
            tmp.delete();
        }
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

    private static void saveCloudMetadata(Context ctx, ThemeItem item, String newKey) throws Exception {
        List<ThemeItem> existing = loadCachedCloudThemes(ctx);
        JSONArray arr = new JSONArray();
        boolean replaced = false;
        for (ThemeItem t : existing) {
            String oldKey = extractLocalKey(t);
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
        writeAtomic(metaFile, arr.toString(2).getBytes(StandardCharsets.UTF_8));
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

    public static String extractLocalKey(ThemeItem item) {
        if (item == null) return "";
        if (!"cloud".equals(item.sourceType)) return item.id == null ? "" : item.id.toLowerCase();
        if (item.id != null && item.id.startsWith("cloud_")) {
            String tail = item.id.substring(6);
            int dash = tail.lastIndexOf('-');
            if (dash > 0 && dash + 1 < tail.length()) return tail.substring(dash + 1).toLowerCase();
            return tail.toLowerCase();
        }
        return inferThemeKey(item.version, item.efiPath == null ? "" : new File(item.efiPath).getName());
    }

    public static String inferThemeKey(String tag, String efiName) {
        if (efiName != null) {
            Matcher m = Pattern.compile("UniXNU_([A-Za-z0-9_-]+)\\.efi", Pattern.CASE_INSENSITIVE).matcher(efiName);
            if (m.matches()) return m.group(1).toLowerCase();
        }
        if (tag != null) {
            int dash = tag.lastIndexOf('-');
            if (dash > 0 && dash + 1 < tag.length()) return tag.substring(dash + 1).toLowerCase();
        }
        return "";
    }

    public static String extractBaseVer(String v) {
        if (v == null) return "";
        Matcher m = Pattern.compile("v?(\\d+\\.\\d+(?:\\.\\d+)?)").matcher(v.trim());
        return m.find() ? ("v" + m.group(1)) : "";
    }

    public static int[] parseSemver(String v) {
        if (v == null) return null;
        Matcher m = Pattern.compile("v?(\\d+)\\.(\\d+)(?:\\.(\\d+))?").matcher(v.trim());
        if (!m.find()) return null;
        return new int[]{
                Integer.parseInt(m.group(1)),
                Integer.parseInt(m.group(2)),
                m.group(3) != null ? Integer.parseInt(m.group(3)) : 0
        };
    }

    public static int compareSemver(String a, String b) {
        int[] pa = parseSemver(a);
        int[] pb = parseSemver(b);
        if (pa == null && pb == null) return 0;
        if (pa == null) return -1;
        if (pb == null) return 1;
        for (int i = 0; i < 3; i++) {
            if (pa[i] != pb[i]) return Integer.compare(pa[i], pb[i]);
        }
        return 0;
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
            conn.setRequestProperty("User-Agent", "ErhaiBootThemes/2.1");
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
                            + ")：请检查网络，或点击「仓库设置」确认仓库名 / Token。");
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
