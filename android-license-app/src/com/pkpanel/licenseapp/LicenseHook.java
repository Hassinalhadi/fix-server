package com.pkpanel.licenseapp;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XSharedPreferences;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

public class LicenseHook implements IXposedHookLoadPackage {
    private static final String TARGET_TALABAT_HOOK = "dev.jing.talabathook";
    private static final String TARGET_RIDER = "com.logistics.rider.talabat";
    private static final String SELF_PKG = "com.pkpanel.licenseapp";
    private static final String PREFS_NAME = "pk_license_app";
    private static final String DEFAULT_CODE = "1962";

    private volatile XSharedPreferences prefs;
    private volatile boolean nativeHooked = false;

    private boolean isTokenAllowed(Object tokenObj) {
        if (tokenObj == null) {
            return false;
        }
        String token = String.valueOf(tokenObj).trim();
        if (token.isEmpty()) {
            return false;
        }
        try {
            if (prefs == null) {
                prefs = new XSharedPreferences(SELF_PKG, PREFS_NAME);
            }
            prefs.reload();
            String enabled = prefs.getString("bridge_enabled", "1");
            if ("0".equals(enabled)) {
                return false;
            }
            String allowedRaw = prefs.getString("allowed_codes", DEFAULT_CODE);
            if (allowedRaw == null || allowedRaw.trim().isEmpty()) {
                return DEFAULT_CODE.equals(token);
            }
            String[] parts = allowedRaw.split("[,\\s]+");
            for (String p : parts) {
                if (p != null && token.equalsIgnoreCase(p.trim())) {
                    return true;
                }
            }
            String saved = prefs.getString("saved_token", "");
            return saved != null && !saved.trim().isEmpty() && token.equalsIgnoreCase(saved.trim());
        } catch (Throwable ignored) {
            return DEFAULT_CODE.equals(token);
        }
    }

    private void hookNativeClass(Class<?> nativeClass) {
        if (nativeClass == null || nativeHooked) {
            return;
        }
        nativeHooked = true;
        XposedBridge.hookAllMethods(nativeClass, "c", new XC_MethodHook() {
            @Override
            protected void beforeHookedMethod(MethodHookParam param) {
                if (param.args != null && param.args.length >= 3 && isTokenAllowed(param.args[2])) {
                    param.setResult(0);
                }
            }
        });

        XposedBridge.hookAllMethods(nativeClass, "l", new XC_MethodHook() {
            @Override
            protected void beforeHookedMethod(MethodHookParam param) {
                if (param.args != null && param.args.length >= 2 && isTokenAllowed(param.args[1])) {
                    param.setResult(new String[]{"200", "", "", "", "", ""});
                }
            }
        });

        XposedBridge.hookAllMethods(nativeClass, "W", new XC_MethodHook() {
            @Override
            protected void beforeHookedMethod(MethodHookParam param) {
                if (param.args != null && param.args.length >= 1 && isTokenAllowed(param.args[0])) {
                    param.setResult(true);
                }
            }
        });
    }

    private void hookQqdClass(Class<?> qqdClass) {
        if (qqdClass == null) {
            return;
        }
        XposedBridge.hookAllMethods(qqdClass, "ay", new XC_MethodHook() {
            @Override
            protected void beforeHookedMethod(MethodHookParam param) {
                if (param.args != null && param.args.length >= 2 && isTokenAllowed(param.args[1])) {
                    param.setResult(0);
                }
            }
        });
    }

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) throws Throwable {
        if (!TARGET_TALABAT_HOOK.equals(lpparam.packageName)
                && !TARGET_RIDER.equals(lpparam.packageName)) {
            return;
        }

        Class<?> nativeClass = XposedHelpers.findClassIfExists(
                "dev.jing.dispatchkit.util.Native", lpparam.classLoader);
        if (nativeClass != null) {
            hookNativeClass(nativeClass);
        }

        Class<?> qqdClass = XposedHelpers.findClassIfExists("Qqd", lpparam.classLoader);
        if (qqdClass != null) {
            hookQqdClass(qqdClass);
        }

        if (TARGET_RIDER.equals(lpparam.packageName) && !nativeHooked) {
            XposedBridge.hookAllMethods(ClassLoader.class, "loadClass", new XC_MethodHook() {
                @Override
                protected void afterHookedMethod(MethodHookParam param) {
                    if (nativeHooked || param.args == null || param.args.length == 0) {
                        return;
                    }
                    Object arg0 = param.args[0];
                    if ("dev.jing.dispatchkit.util.Native".equals(arg0)) {
                        Object res = param.getResult();
                        if (res instanceof Class<?>) {
                            hookNativeClass((Class<?>) res);
                        }
                    } else if ("Qqd".equals(arg0)) {
                        Object res = param.getResult();
                        if (res instanceof Class<?>) {
                            hookQqdClass((Class<?>) res);
                        }
                    }
                }
            });
        }

        XposedBridge.log("PKLicenseApp bridge active in " + lpparam.packageName);
    }
}
