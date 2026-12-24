package de.robv.android.xposed;

public final class XSharedPreferences {
    public XSharedPreferences(String packageName, String prefFileName) {}
    public void reload() {}
    public String getString(String key, String defValue) { return defValue; }
}
