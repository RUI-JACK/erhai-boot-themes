package com.ray.erhaiboot;

public final class ThemeItem {
    public final String id;
    public final String name;
    public final String subtitle;
    public final String version;
    public final String sha256;
    public final String sourceType; // "builtin", "stock", "cloud"
    public final String efiPath;    // asset path (builtin/stock) or absolute file path (cloud)
    public final String previewPath; // asset path or absolute file path, may be null

    public ThemeItem(
            String id,
            String name,
            String subtitle,
            String version,
            String sha256,
            String sourceType,
            String efiPath,
            String previewPath) {
        this.id = id;
        this.name = name;
        this.subtitle = subtitle;
        this.version = version;
        this.sha256 = sha256 == null ? "" : sha256.toLowerCase();
        this.sourceType = sourceType;
        this.efiPath = efiPath;
        this.previewPath = previewPath;
    }

    public boolean isAsset() {
        return "builtin".equals(sourceType) || "stock".equals(sourceType);
    }
}
