package com.pkpanel.mapsfix;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
    private static final String PREFS_NAME = "maps_fix_prefs";
    private static final String KEY_MAPS_API = "maps_api_key";
    private static final String KEY_SERVER_URL = "server_url";

    private EditText keyInput;
    private EditText serverInput;
    private EditText passInput;
    private TextView statusText;

    @SuppressWarnings("deprecation")
    private SharedPreferences openPrefs(boolean[] worldReadableOut) {
        try {
            SharedPreferences p = getSharedPreferences(PREFS_NAME, Context.MODE_WORLD_READABLE);
            if (worldReadableOut != null && worldReadableOut.length > 0) {
                worldReadableOut[0] = true;
            }
            return p;
        } catch (SecurityException ignored) {
            if (worldReadableOut != null && worldReadableOut.length > 0) {
                worldReadableOut[0] = false;
            }
            return getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        boolean[] isWorldReadable = new boolean[1];
        SharedPreferences prefs = openPrefs(isWorldReadable);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#060b16"));
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(44, 72, 44, 56);
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("PK Maps Fix");
        title.setTextColor(Color.parseColor("#6ee7b7"));
        title.setTextSize(24);
        title.setTypeface(null, Typeface.BOLD);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("وحدة LSPosed خفيفة لحقن مفتاح خرائط جوجل داخل TalabatAssistant بدون تعديل الـ APK الأصلي.");
        sub.setTextColor(Color.parseColor("#94a3b8"));
        sub.setTextSize(13);
        sub.setPadding(0, 12, 0, 28);
        root.addView(sub);

        statusText = new TextView(this);
        statusText.setTextSize(13);
        statusText.setPadding(24, 20, 24, 20);
        GradientDrawable statusBg = new GradientDrawable();
        statusBg.setCornerRadius(20);
        if (isWorldReadable[0]) {
            statusBg.setColor(Color.parseColor("#064e3b"));
            statusText.setTextColor(Color.parseColor("#6ee7b7"));
            statusText.setText("LSPosed New XSharedPreferences: مفعّل ✓\nتأكد من تحديد TalabatAssistant (dev.jing.talabathook) في نطاق الوحدة ثم أعد تشغيل TalabatAssistant.");
        } else {
            statusBg.setColor(Color.parseColor("#451a03"));
            statusText.setTextColor(Color.parseColor("#fcd34d"));
            statusText.setText("الوحدة غير مفعّلة في LSPosed بعد.\nفعّل PK Maps Fix داخل LSPosed وحدد TalabatAssistant ثم أعد فتح هذا التطبيق.");
        }
        statusText.setBackground(statusBg);
        root.addView(statusText);

        addLabel(root, "مفتاح Google Maps API (Maps SDK for Android)");
        keyInput = createInput("AIzaSy...", prefs.getString(KEY_MAPS_API, BuildConfig.DEFAULT_MAPS_KEY), false);
        root.addView(keyInput);

        Button saveBtn = createButton("حفظ المفتاح وتطبيقه", "#10b981", "#022c22");
        saveBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String k = keyInput.getText().toString().trim();
                SharedPreferences p = openPrefs(null);
                p.edit().putString(KEY_MAPS_API, k).commit();
                Toast.makeText(MainActivity.this,
                        k.isEmpty() ? "تم مسح المفتاح" : "تم الحفظ! أعد تشغيل TalabatAssistant لتطبيق المفتاح.",
                        Toast.LENGTH_LONG).show();
            }
        });
        root.addView(saveBtn);

        addLabel(root, "مزامنة اختيارية من خادم PK Panel (Flask / Express)");
        serverInput = createInput("https://hassinalhadi.pythonanywhere.com",
                prefs.getString(KEY_SERVER_URL, BuildConfig.DEFAULT_SERVER_URL), false);
        root.addView(serverInput);

        passInput = createInput("كلمة مرور اللوحة (Admin / Reseller)", "", true);
        root.addView(passInput);

        Button syncBtn = createButton("جلب المفتاح من الخادم", "#0ea5e9", "#082f49");
        syncBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                syncFromServer();
            }
        });
        root.addView(syncBtn);

        setContentView(scroll);
    }

    private void syncFromServer() {
        final String baseUrl = serverInput.getText().toString().trim().replaceAll("/+$", "");
        final String pass = passInput.getText().toString().trim();
        if (baseUrl.isEmpty() || pass.isEmpty()) {
            Toast.makeText(this, "أدخل رابط الخادم وكلمة المرور", Toast.LENGTH_SHORT).show();
            return;
        }
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    URL url = new URL(baseUrl + "/api/reseller/maps-config");
                    HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("GET");
                    conn.setConnectTimeout(10000);
                    conn.setReadTimeout(10000);
                    conn.setRequestProperty("X-Admin-Key", pass);
                    int code = conn.getResponseCode();
                    InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
                    ByteArrayOutputStream baos = new ByteArrayOutputStream();
                    if (is != null) {
                        byte[] buf = new byte[2048];
                        int n;
                        while ((n = is.read(buf)) != -1) {
                            baos.write(buf, 0, n);
                        }
                        is.close();
                    }
                    conn.disconnect();
                    String body = new String(baos.toByteArray(), StandardCharsets.UTF_8);
                    final JSONObject obj = new JSONObject(body);
                    final String fetchedKey = obj.optString("apiKey", "").trim();
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (code == 200 && !fetchedKey.isEmpty()) {
                                keyInput.setText(fetchedKey);
                                SharedPreferences p = openPrefs(null);
                                p.edit()
                                        .putString(KEY_MAPS_API, fetchedKey)
                                        .putString(KEY_SERVER_URL, baseUrl)
                                        .commit();
                                Toast.makeText(MainActivity.this, "تم جلب المفتاح وحفظه بنجاح ✓", Toast.LENGTH_LONG).show();
                            } else if (code == 200) {
                                Toast.makeText(MainActivity.this,
                                        "الخادم متصل (200) لكن مفتاح GOOGLE_MAPS_API_KEY غير مضاف على الخادم. أضفه في إعدادات الخادم أو اكتبه في الأعلى ثم احفظ.",
                                        Toast.LENGTH_LONG).show();
                            } else {
                                Toast.makeText(MainActivity.this,
                                        obj.optString("message", "تعذر جلب المفتاح (" + code + ")"),
                                        Toast.LENGTH_LONG).show();
                            }
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            Toast.makeText(MainActivity.this, "خطأ اتصال: " + e.getMessage(), Toast.LENGTH_LONG).show();
                        }
                    });
                }
            }
        }).start();
    }

    private void addLabel(LinearLayout parent, String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor("#cbd5e1"));
        tv.setTextSize(13);
        tv.setTypeface(null, Typeface.BOLD);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = 32;
        lp.bottomMargin = 10;
        tv.setLayoutParams(lp);
        parent.addView(tv);
    }

    private EditText createInput(String hint, String value, boolean isPassword) {
        EditText et = new EditText(this);
        et.setHint(hint);
        et.setText(value);
        et.setTextColor(Color.parseColor("#f8fafc"));
        et.setHintTextColor(Color.parseColor("#64748b"));
        et.setTextSize(14);
        et.setPadding(28, 24, 28, 24);
        et.setSingleLine(true);
        if (isPassword) {
            et.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        }
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor("#0f172a"));
        bg.setCornerRadius(18);
        bg.setStroke(2, Color.parseColor("#334155"));
        et.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = 18;
        et.setLayoutParams(lp);
        return et;
    }

    private Button createButton(String text, String bgHex, String textHex) {
        Button btn = new Button(this);
        btn.setText(text);
        btn.setTextColor(Color.parseColor(textHex));
        btn.setTextSize(14);
        btn.setTypeface(null, Typeface.BOLD);
        btn.setGravity(Gravity.CENTER);
        btn.setPadding(24, 24, 24, 24);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor(bgHex));
        bg.setCornerRadius(18);
        btn.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = 14;
        btn.setLayoutParams(lp);
        return btn;
    }
}
