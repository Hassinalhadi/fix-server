package com.pkpanel.licenseapp;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {
    private static final String PREFS_NAME = "pk_license_app";
    private static final String KEY_ALLOWED_CODES = "allowed_codes";
    private static final String KEY_BRIDGE_ENABLED = "bridge_enabled";
    private static final String DEFAULT_CODES = "1962";

    private SharedPreferences prefs;
    private boolean isWorldReadable;
    private TextView xposedStatusText;
    private TextView controllerStateText;
    private EditText codesInput;
    private Button toggleBridgeBtn;

    @SuppressWarnings("deprecation")
    private SharedPreferences openSharedPrefs() {
        try {
            SharedPreferences p = getSharedPreferences(PREFS_NAME, Context.MODE_WORLD_READABLE);
            isWorldReadable = true;
            return p;
        } catch (SecurityException ignored) {
            isWorldReadable = false;
            return getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        }
    }

    private void ensureDefaults() {
        if (!prefs.contains(KEY_BRIDGE_ENABLED) || !prefs.contains(KEY_ALLOWED_CODES)) {
            prefs.edit()
                    .putString(KEY_BRIDGE_ENABLED, prefs.getString(KEY_BRIDGE_ENABLED, "1"))
                    .putString(KEY_ALLOWED_CODES, prefs.getString(KEY_ALLOWED_CODES, DEFAULT_CODES))
                    .commit();
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = openSharedPrefs();
        ensureDefaults();

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0b1120"));
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(48, 72, 48, 64);
        scroll.addView(root);

        TextView headerTitle = new TextView(this);
        headerTitle.setText("PK License Manager");
        headerTitle.setTextColor(Color.parseColor("#f9fafb"));
        headerTitle.setTextSize(24);
        headerTitle.setTypeface(null, Typeface.BOLD);
        root.addView(headerTitle);

        TextView headerSub = new TextView(this);
        headerSub.setText("المسؤول المستقل لتفعيل TalabatAssistant عبر LSPosed بدون تعديل ملفه الأصلي.");
        headerSub.setTextColor(Color.parseColor("#9ca3af"));
        headerSub.setTextSize(13);
        headerSub.setPadding(0, 10, 0, 28);
        root.addView(headerSub);

        xposedStatusText = new TextView(this);
        xposedStatusText.setTextSize(13);
        xposedStatusText.setPadding(28, 22, 28, 22);
        GradientDrawable statusBg = new GradientDrawable();
        statusBg.setCornerRadius(22);
        if (isWorldReadable) {
            statusBg.setColor(Color.parseColor("#064e3b"));
            statusBg.setStroke(2, Color.parseColor("#10b981"));
            xposedStatusText.setTextColor(Color.parseColor("#6ee7b7"));
            xposedStatusText.setText("ربط LSPosed مفعّل ✓\nمربوط مع TalabatAssistant — اذهب إلى بوابة الترخيص داخل TalabatAssistant واكتب 1962 وسيفتح مباشرة.");
        } else {
            statusBg.setColor(Color.parseColor("#451a03"));
            statusBg.setStroke(2, Color.parseColor("#f59e0b"));
            xposedStatusText.setTextColor(Color.parseColor("#fcd34d"));
            xposedStatusText.setText("الوحدة غير مفعّلة في LSPosed بعد.\n1) فعّل PK License App داخل LSPosed\n2) حدد TalabatAssistant وتطبيق طلبات في النطاق\n3) أعد فتح هذا التطبيق ثم افتح TalabatAssistant.");
        }
        xposedStatusText.setBackground(statusBg);
        LinearLayout.LayoutParams statusLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        statusLp.bottomMargin = 26;
        xposedStatusText.setLayoutParams(statusLp);
        root.addView(xposedStatusText);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(42, 44, 42, 44);
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(Color.parseColor("#111827"));
        cardBg.setCornerRadius(32);
        cardBg.setStroke(2, Color.parseColor("#1f2937"));
        card.setBackground(cardBg);
        root.addView(card);

        controllerStateText = new TextView(this);
        controllerStateText.setTextSize(16);
        controllerStateText.setTypeface(null, Typeface.BOLD);
        controllerStateText.setPadding(0, 0, 0, 20);
        card.addView(controllerStateText);

        TextView codesLabel = new TextView(this);
        codesLabel.setText("أكواد التفعيل المعتمدة في بوابة ترخيص TalabatAssistant (مفصولة بفاصلة):");
        codesLabel.setTextColor(Color.parseColor("#cbd5e1"));
        codesLabel.setTextSize(13);
        codesLabel.setPadding(0, 8, 0, 12);
        card.addView(codesLabel);

        codesInput = new EditText(this);
        codesInput.setHint("1962");
        codesInput.setText(prefs.getString(KEY_ALLOWED_CODES, DEFAULT_CODES));
        codesInput.setTextColor(Color.parseColor("#f9fafb"));
        codesInput.setHintTextColor(Color.parseColor("#6b7280"));
        codesInput.setTextSize(16);
        codesInput.setSingleLine(true);
        codesInput.setPadding(30, 26, 30, 26);
        GradientDrawable inputBg = new GradientDrawable();
        inputBg.setColor(Color.parseColor("#030712"));
        inputBg.setCornerRadius(20);
        inputBg.setStroke(2, Color.parseColor("#374151"));
        codesInput.setBackground(inputBg);
        LinearLayout.LayoutParams inputLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        inputLp.bottomMargin = 22;
        codesInput.setLayoutParams(inputLp);
        card.addView(codesInput);

        Button saveBtn = buildButton("حفظ الأكواد المعتمدة", "#10b981", "#022c22");
        saveBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String raw = codesInput.getText().toString().trim();
                if (raw.isEmpty()) {
                    raw = DEFAULT_CODES;
                    codesInput.setText(raw);
                }
                prefs = openSharedPrefs();
                prefs.edit()
                        .putString(KEY_ALLOWED_CODES, raw)
                        .putString(KEY_BRIDGE_ENABLED, "1")
                        .commit();
                renderState();
                Toast.makeText(MainActivity.this, "تم حفظ الأكواد ✓ يعمل الآن داخل TalabatAssistant.", Toast.LENGTH_LONG).show();
            }
        });
        card.addView(saveBtn);

        toggleBridgeBtn = buildButton("", "#1f2937", "#e5e7eb");
        toggleBridgeBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                prefs = openSharedPrefs();
                boolean currentlyOn = !"0".equals(prefs.getString(KEY_BRIDGE_ENABLED, "1"));
                prefs.edit().putString(KEY_BRIDGE_ENABLED, currentlyOn ? "0" : "1").commit();
                renderState();
            }
        });
        card.addView(toggleBridgeBtn);

        setContentView(scroll);
        renderState();
    }

    private void renderState() {
        boolean isOn = !"0".equals(prefs.getString(KEY_BRIDGE_ENABLED, "1"));
        String codes = prefs.getString(KEY_ALLOWED_CODES, DEFAULT_CODES);
        if (isOn) {
            controllerStateText.setText("الحالة: المسؤول مفعّل ✓ (الأكواد النشطة: " + codes + ")");
            controllerStateText.setTextColor(Color.parseColor("#6ee7b7"));
            toggleBridgeBtn.setText("إيقاف التحقق مؤقتاً");
        } else {
            controllerStateText.setText("الحالة: متوقف مؤقتاً");
            controllerStateText.setTextColor(Color.parseColor("#fca5a5"));
            toggleBridgeBtn.setText("إعادة تشغيل المسؤول");
        }
    }

    private Button buildButton(String label, String bgHex, String textHex) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setTextColor(Color.parseColor(textHex));
        btn.setTextSize(15);
        btn.setTypeface(null, Typeface.BOLD);
        btn.setGravity(Gravity.CENTER);
        btn.setPadding(28, 28, 28, 28);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor(bgHex));
        bg.setCornerRadius(20);
        btn.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = 14;
        btn.setLayoutParams(lp);
        return btn;
    }
}
