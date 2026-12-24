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

public class MainActivity extends Activity {
    private static final String PREFS_NAME = "pk_license_app";
    private static final String KEY_ACTIVATED = "is_activated";
    private static final String KEY_TOKEN = "saved_token";
    private static final String KEY_BRIDGE_ENABLED = "bridge_enabled";
    private static final String VALID_CODE = "1962";

    private SharedPreferences prefs;
    private boolean isWorldReadable;
    private LinearLayout activationView;
    private LinearLayout activatedView;
    private EditText licenseInput;
    private TextView errorText;
    private TextView activatedCodeText;
    private TextView xposedStatusText;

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

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = openSharedPrefs();

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0b1120"));
        scroll.setFillViewport(true);

        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        container.setGravity(Gravity.CENTER_VERTICAL);
        container.setPadding(52, 72, 52, 72);
        scroll.addView(container);

        xposedStatusText = new TextView(this);
        xposedStatusText.setTextSize(13);
        xposedStatusText.setPadding(28, 22, 28, 22);
        GradientDrawable statusBg = new GradientDrawable();
        statusBg.setCornerRadius(22);
        if (isWorldReadable) {
            statusBg.setColor(Color.parseColor("#064e3b"));
            statusBg.setStroke(2, Color.parseColor("#10b981"));
            xposedStatusText.setTextColor(Color.parseColor("#6ee7b7"));
            xposedStatusText.setText("ربط LSPosed مفعّل ✓\nمربوط مع TalabatAssistant — اكتب 1962 هنا ثم في بوابة الترخيص.");
        } else {
            statusBg.setColor(Color.parseColor("#451a03"));
            statusBg.setStroke(2, Color.parseColor("#f59e0b"));
            xposedStatusText.setTextColor(Color.parseColor("#fcd34d"));
            xposedStatusText.setText("الوحدة غير مفعّلة في LSPosed بعد.\nفعّل PK License App في LSPosed وحدد TalabatAssistant ثم أعد الفتح.");
        }
        xposedStatusText.setBackground(statusBg);
        LinearLayout.LayoutParams statusLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        statusLp.bottomMargin = 28;
        xposedStatusText.setLayoutParams(statusLp);
        container.addView(xposedStatusText);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(48, 52, 48, 52);
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(Color.parseColor("#111827"));
        cardBg.setCornerRadius(36);
        cardBg.setStroke(2, Color.parseColor("#1f2937"));
        card.setBackground(cardBg);
        container.addView(card);

        activationView = new LinearLayout(this);
        activationView.setOrientation(LinearLayout.VERTICAL);

        TextView title = new TextView(this);
        title.setText("PK License App");
        title.setTextColor(Color.parseColor("#f9fafb"));
        title.setTextSize(24);
        title.setTypeface(null, Typeface.BOLD);
        activationView.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("أدخل رمز الترخيص 1962 لتفعيل التطبيق والربط مع TalabatAssistant.");
        subtitle.setTextColor(Color.parseColor("#9ca3af"));
        subtitle.setTextSize(14);
        subtitle.setPadding(0, 12, 0, 32);
        activationView.addView(subtitle);

        licenseInput = new EditText(this);
        licenseInput.setHint("أدخل رمز الترخيص (1962)");
        licenseInput.setTextColor(Color.parseColor("#f9fafb"));
        licenseInput.setHintTextColor(Color.parseColor("#6b7280"));
        licenseInput.setTextSize(16);
        licenseInput.setSingleLine(true);
        licenseInput.setPadding(32, 28, 32, 28);
        GradientDrawable inputBg = new GradientDrawable();
        inputBg.setColor(Color.parseColor("#030712"));
        inputBg.setCornerRadius(22);
        inputBg.setStroke(2, Color.parseColor("#374151"));
        licenseInput.setBackground(inputBg);
        LinearLayout.LayoutParams inputLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        inputLp.bottomMargin = 20;
        licenseInput.setLayoutParams(inputLp);
        activationView.addView(licenseInput);

        errorText = new TextView(this);
        errorText.setTextColor(Color.parseColor("#f87171"));
        errorText.setTextSize(13);
        errorText.setVisibility(View.GONE);
        errorText.setPadding(4, 0, 4, 20);
        activationView.addView(errorText);

        Button activateBtn = buildButton("تفعيل", "#10b981", "#022c22");
        activateBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String code = licenseInput.getText().toString().trim();
                if (VALID_CODE.equals(code)) {
                    prefs = openSharedPrefs();
                    prefs.edit()
                            .putBoolean(KEY_ACTIVATED, true)
                            .putString(KEY_TOKEN, code)
                            .putString(KEY_BRIDGE_ENABLED, "1")
                            .commit();
                    errorText.setVisibility(View.GONE);
                    renderState();
                } else {
                    errorText.setText("رمز الترخيص غير صحيح. أدخل 1962.");
                    errorText.setVisibility(View.VISIBLE);
                }
            }
        });
        activationView.addView(activateBtn);
        card.addView(activationView);

        activatedView = new LinearLayout(this);
        activatedView.setOrientation(LinearLayout.VERTICAL);
        activatedView.setGravity(Gravity.CENTER_HORIZONTAL);

        TextView checkIcon = new TextView(this);
        checkIcon.setText("✓");
        checkIcon.setTextColor(Color.parseColor("#10b981"));
        checkIcon.setTextSize(42);
        checkIcon.setTypeface(null, Typeface.BOLD);
        checkIcon.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams iconLp = new LinearLayout.LayoutParams(160, 160);
        iconLp.bottomMargin = 28;
        checkIcon.setLayoutParams(iconLp);
        GradientDrawable iconBg = new GradientDrawable();
        iconBg.setColor(Color.parseColor("#064e3b"));
        iconBg.setCornerRadius(80);
        iconBg.setStroke(2, Color.parseColor("#10b981"));
        checkIcon.setBackground(iconBg);
        activatedView.addView(checkIcon);

        TextView activeTitle = new TextView(this);
        activeTitle.setText("تطبيق مفعل");
        activeTitle.setTextColor(Color.parseColor("#6ee7b7"));
        activeTitle.setTextSize(26);
        activeTitle.setTypeface(null, Typeface.BOLD);
        activeTitle.setGravity(Gravity.CENTER);
        activatedView.addView(activeTitle);

        activatedCodeText = new TextView(this);
        activatedCodeText.setTextColor(Color.parseColor("#cbd5e1"));
        activatedCodeText.setTextSize(14);
        activatedCodeText.setGravity(Gravity.CENTER);
        activatedCodeText.setPadding(0, 16, 0, 40);
        activatedView.addView(activatedCodeText);

        Button resetBtn = buildButton("تغيير / إيقاف الترخيص", "#1f2937", "#e5e7eb");
        resetBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                prefs = openSharedPrefs();
                prefs.edit()
                        .putBoolean(KEY_ACTIVATED, false)
                        .putString(KEY_TOKEN, "")
                        .putString(KEY_BRIDGE_ENABLED, "0")
                        .commit();
                licenseInput.setText("");
                errorText.setVisibility(View.GONE);
                renderState();
            }
        });
        activatedView.addView(resetBtn);
        card.addView(activatedView);

        setContentView(scroll);
        renderState();
    }

    private void renderState() {
        boolean isActivated = prefs.getBoolean(KEY_ACTIVATED, false);
        String savedToken = prefs.getString(KEY_TOKEN, "");
        if (isActivated && VALID_CODE.equals(savedToken)) {
            activationView.setVisibility(View.GONE);
            activatedView.setVisibility(View.VISIBLE);
            activatedCodeText.setText("الترخيص النشط: " + savedToken + "\nافتح TalabatAssistant واكتب 1962 في بوابة الترخيص.");
        } else {
            activationView.setVisibility(View.VISIBLE);
            activatedView.setVisibility(View.GONE);
        }
    }

    private Button buildButton(String label, String bgHex, String textHex) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setTextColor(Color.parseColor(textHex));
        btn.setTextSize(16);
        btn.setTypeface(null, Typeface.BOLD);
        btn.setGravity(Gravity.CENTER);
        btn.setPadding(32, 30, 32, 30);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor(bgHex));
        bg.setCornerRadius(22);
        btn.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        btn.setLayoutParams(lp);
        return btn;
    }
}
