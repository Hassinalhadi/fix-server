package com.pkpanel.mapsfix;

import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.os.Bundle;
import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XSharedPreferences;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

public class MapsFixHook implements IXposedHookLoadPackage {
    private static final String TARGET_PKG = "dev.jing.talabathook";
    private static final String SELF_PKG = "com.pkpanel.mapsfix";
    private static final String PREFS_NAME = "maps_fix_prefs";
    private static final String META_KEY = "com.google.android.geo.API_KEY";

    private volatile XSharedPreferences prefs;

    private String resolveMapsKey() {
        try {
            if (prefs == null) {
                prefs = new XSharedPreferences(SELF_PKG, PREFS_NAME);
            }
            prefs.reload();
            String saved = prefs.getString("maps_api_key", "");
            if (saved != null && !saved.trim().isEmpty()) {
                return saved.trim();
            }
        } catch (Throwable ignored) {}
        String def = BuildConfig.DEFAULT_MAPS_KEY;
        return def != null ? def.trim() : "";
    }

    private void patchResultObject(Object result, String apiKey) {
        if (result == null || apiKey == null || apiKey.isEmpty()) return;
        if (result instanceof ApplicationInfo) {
            ApplicationInfo ai = (ApplicationInfo) result;
            if (TARGET_PKG.equals(ai.packageName)) {
                if (ai.metaData == null) {
                    ai.metaData = new Bundle();
                }
                ai.metaData.putString(META_KEY, apiKey);
            }
        } else if (result instanceof PackageInfo) {
            PackageInfo pi = (PackageInfo) result;
            if (pi.applicationInfo != null && TARGET_PKG.equals(pi.applicationInfo.packageName)) {
                if (pi.applicationInfo.metaData == null) {
                    pi.applicationInfo.metaData = new Bundle();
                }
                pi.applicationInfo.metaData.putString(META_KEY, apiKey);
            }
        } else if (result instanceof Bundle) {
            Bundle b = (Bundle) result;
            if (b.containsKey(META_KEY)) {
                b.putString(META_KEY, apiKey);
            }
        }
    }

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) throws Throwable {
        if (!TARGET_PKG.equals(lpparam.packageName)) {
            return;
        }

        Class<?> appPmClass = XposedHelpers.findClassIfExists(
                "android.app.ApplicationPackageManager", lpparam.classLoader);
        if (appPmClass != null) {
            XposedBridge.hookAllMethods(appPmClass, "getApplicationInfo", new XC_MethodHook() {
                @Override
                protected void afterHookedMethod(MethodHookParam param) {
                    String apiKey = resolveMapsKey();
                    if (!apiKey.isEmpty()) {
                        patchResultObject(param.getResult(), apiKey);
                    }
                }
            });

            XposedBridge.hookAllMethods(appPmClass, "getPackageInfo", new XC_MethodHook() {
                @Override
                protected void afterHookedMethod(MethodHookParam param) {
                    String apiKey = resolveMapsKey();
                    if (!apiKey.isEmpty()) {
                        patchResultObject(param.getResult(), apiKey);
                    }
                }
            });
        }

        Class<?> baseBundleClass = XposedHelpers.findClassIfExists(
                "android.os.BaseBundle", lpparam.classLoader);
        if (baseBundleClass != null) {
            XposedBridge.hookAllMethods(baseBundleClass, "getString", new XC_MethodHook() {
                @Override
                protected void beforeHookedMethod(MethodHookParam param) {
                    if (param.args != null && param.args.length >= 1 && META_KEY.equals(param.args[0])) {
                        String apiKey = resolveMapsKey();
                        if (!apiKey.isEmpty()) {
                            param.setResult(apiKey);
                        }
                    }
                }
            });
        }

        Class<?> nativeClass = XposedHelpers.findClassIfExists(
                "dev.jing.dispatchkit.util.Native", lpparam.classLoader);
        if (nativeClass != null) {
            XposedBridge.hookAllMethods(nativeClass, "v", new XC_MethodHook() {
                @Override
                protected void afterHookedMethod(MethodHookParam param) {
                    String apiKey = resolveMapsKey();
                    if (!apiKey.isEmpty()) {
                        patchResultObject(param.getResult(), apiKey);
                    }
                }
            });

            XposedBridge.hookAllMethods(nativeClass, "c", new XC_MethodHook() {
                @Override
                protected void beforeHookedMethod(MethodHookParam param) {
                    if (param.args != null && param.args.length >= 3 && param.args[2] != null) {
                        if ("1962".equals(String.valueOf(param.args[2]).trim())) {
                            param.setResult(0);
                        }
                    }
                }
            });

            XposedBridge.hookAllMethods(nativeClass, "l", new XC_MethodHook() {
                @Override
                protected void beforeHookedMethod(MethodHookParam param) {
                    if (param.args != null && param.args.length >= 2 && param.args[1] != null) {
                        if ("1962".equals(String.valueOf(param.args[1]).trim())) {
                            param.setResult(new String[]{"200", "", "", "", "", ""});
                        }
                    }
                }
            });
        }

        XposedBridge.log("PKMapsFix loaded for " + TARGET_PKG);
    }
}
