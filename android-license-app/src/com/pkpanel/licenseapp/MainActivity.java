package com.pkpanel.licenseapp;

import android.app.Activity;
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
    private static final String VALID_CODE = "1962";

    private SharedPreferences prefs;
    private LinearLayout activationView;
    private LinearLayout activatedView;
    private EditText licenseInput;
    private TextView errorText;
    private TextView activatedCodeText;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#0b1120"));
        scroll.setFillViewport(true);

        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        container.setGravity(Gravity.CENTER_VERTICAL);
        container.setPadding(52, 80, 52, 80);
        scroll.addView(container);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(48, 56, 48, 56);
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(Color.parseColor("#111827"));
        cardBg.setCornerRadius(36);
        cardBg.setStroke(2, Color.parseColor("#1f2937"));
        card.setBackground(cardBg);
        container.addView(card);

        // --- Activation Form View ---
        activationView = new LinearLayout(this);
        activationView.setOrientation(LinearLayout.VERTICAL);

        TextView title = new TextView(this);
        title.setText("تفعيل التطبيق");
        title.setTextColor(Color.parseColor("#f9fafb"));
        title.setTextSize(24);
        title.setTypeface(null, Typeface.BOLD);
        activationView.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("أدخل رمز الترخيص للمتابعة وتفعيل التطبيق.");
        subtitle.setTextColor(Color.parseColor("#9ca3af"));
        subtitle.setTextSize(14);
        subtitle.setPadding(0, 12, 0, 36);
        activationView.addView(subtitle);

        licenseInput = new EditText(this);
        licenseInput.setHint("أدخل رمز الترخيص (مثال: 1962)");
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
                    prefs.edit()
                            .putBoolean(KEY_ACTIVATED, true)
                            .putString(KEY_TOKEN, code)
                            .apply();
                    errorText.setVisibility(View.GONE);
                    renderState();
                } else {
                    errorText.setText("رمز الترخيص غير صحيح. يرجى إدخال الرمز الصحيح.");
                    errorText.setVisibility(View.VISIBLE);
                }
            }
        });
        activationView.addView(activateBtn);
        card.addView(activationView);

        // --- Activated View ---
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
        activatedCodeText.setTextSize(15);
        activatedCodeText.setGravity(Gravity.CENTER);
        activatedCodeText.setPadding(0, 14, 0, 44);
        activatedView.addView(activatedCodeText);

        Button resetBtn = buildButton("تغيير الترخيص", "#1f2937", "#e5e7eb");
        resetBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                prefs.edit().clear().apply();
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
            activatedCodeText.setText("الترخيص النشط: " + savedToken);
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
