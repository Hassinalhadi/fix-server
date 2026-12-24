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
            if (DEFAULT_CODE.equals(token)) {
                return true;
            }
            String saved = prefs.getString("saved_token", "");
            return saved != null && !saved.trim().isEmpty() && saved.trim().equals(token);
        } catch (Throwable ignored) {
            return DEFAULT_CODE.equals(token);
        }
    }

    private void hookTargetClasses(ClassLoader classLoader) {
        if (classLoader == null) {
            return;
        }
        Class<?> nativeClass = XposedHelpers.findClassIfExists(
                "dev.jing.dispatchkit.util.Native", classLoader);
        if (nativeClass != null) {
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
        }

        Class<?> qqdClass = XposedHelpers.findClassIfExists("Qqd", classLoader);
        if (qqdClass != null) {
            XposedBridge.hookAllMethods(qqdClass, "ay", new XC_MethodHook() {
                @Override
                protected void beforeHookedMethod(MethodHookParam param) {
                    if (param.args != null && param.args.length >= 2 && isTokenAllowed(param.args[1])) {
                        param.setResult(0);
                    }
                }
            });
        }
    }

    @Override
    public void handleLoadPackage(final XC_LoadPackage.LoadPackageParam lpparam) throws Throwable {
        if (!TARGET_TALABAT_HOOK.equals(lpparam.packageName)
                && !TARGET_RIDER.equals(lpparam.packageName)) {
            return;
        }
        hookTargetClasses(lpparam.classLoader);
        XposedBridge.log("PKLicenseApp hook active for " + lpparam.packageName);
    }
}
