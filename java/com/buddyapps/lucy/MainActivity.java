package com.buddyapps.lucy;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognizerIntent;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final int REQ_VOICE = 42;
    private static final int REQ_NOTIFICATIONS = 44;
    private static final String PREF = "lucy_gemini";
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());

    private LinearLayout chatList;
    private ScrollView scroll;
    private EditText prompt;
    private TextView statusText;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#F8FAFE"));

        root.addView(buildHeader());

        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        chatList = new LinearLayout(this);
        chatList.setOrientation(LinearLayout.VERTICAL);
        chatList.setPadding(dp(18), dp(12), dp(18), dp(18));
        scroll.addView(chatList, new ScrollView.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        LinearLayout.LayoutParams chatParams = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(scroll, chatParams);

        root.addView(buildSuggestions());
        root.addView(buildComposer());
        setContentView(root);

        addWelcome();
        startBackgroundService();
    }

    private View buildHeader() {
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(dp(18), dp(14), dp(18), dp(12));
        header.setBackgroundColor(Color.WHITE);

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);

        TextView logo = new TextView(this);
        logo.setText("Lucy");
        logo.setTextSize(22);
        logo.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        logo.setTextColor(Color.parseColor("#202124"));
        LinearLayout.LayoutParams logoParams = new LinearLayout.LayoutParams(
            0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        top.addView(logo, logoParams);

        statusText = new TextView(this);
        statusText.setText("● Segundo plano");
        statusText.setTextSize(12);
        statusText.setTextColor(Color.parseColor("#188038"));
        statusText.setPadding(dp(8), dp(5), dp(8), dp(5));
        statusText.setBackground(makeRound("#E6F4EA", dp(14)));
        top.addView(statusText);

        Button settings = textButton("Ajustes");
        settings.setOnClickListener(v -> showSettings());
        top.addView(settings);
        header.addView(top);

        TextView subtitle = new TextView(this);
        subtitle.setText("Asistente inteligente");
        subtitle.setTextSize(13);
        subtitle.setTextColor(Color.parseColor("#5F6368"));
        subtitle.setPadding(dp(2), dp(2), 0, 0);
        header.addView(subtitle);
        return header;
    }

    private View buildSuggestions() {
        HorizontalScrollView hs = new HorizontalScrollView(this);
        hs.setHorizontalScrollBarEnabled(false);
        hs.setPadding(dp(10), dp(4), dp(10), dp(4));

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.addView(suggestion("Resume un texto"));
        row.addView(suggestion("Explícame un tema"));
        row.addView(suggestion("¿Qué hora es?"));
        row.addView(suggestion("Ideas creativas"));
        hs.addView(row);
        return hs;
    }

    private View suggestion(final String text) {
        TextView chip = new TextView(this);
        chip.setText(text);
        chip.setTextSize(13);
        chip.setTextColor(Color.parseColor("#444746"));
        chip.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        chip.setPadding(dp(14), dp(9), dp(14), dp(9));
        chip.setBackground(makeRound("#FFFFFF", dp(18)));
        chip.setElevation(dp(2));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.setMargins(dp(6), dp(4), dp(6), dp(4));
        chip.setLayoutParams(p);
        chip.setOnClickListener(v -> {
            prompt.setText(text);
            sendMessage();
        });
        return chip;
    }

    private View buildComposer() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.HORIZONTAL);
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(dp(12), dp(8), dp(12), dp(12));
        box.setBackgroundColor(Color.WHITE);

        Button mic = roundIcon("♪");
        mic.setOnClickListener(v -> startVoice());
        box.addView(mic);

        prompt = new EditText(this);
        prompt.setHint("Escribe una pregunta...");
        prompt.setSingleLine(false);
        prompt.setMaxLines(4);
        prompt.setImeOptions(EditorInfo.IME_ACTION_SEND);
        prompt.setBackground(makeRound("#F1F3F4", dp(24)));
        prompt.setPadding(dp(16), dp(12), dp(16), dp(12));
        prompt.setTextSize(15);
        prompt.setTextColor(Color.parseColor("#202124"));
        prompt.setHintTextColor(Color.parseColor("#80868B"));
        LinearLayout.LayoutParams promptParams = new LinearLayout.LayoutParams(
            0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        promptParams.setMargins(dp(8), 0, dp(8), 0);
        prompt.setLayoutParams(promptParams);
        prompt.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == EditorInfo.IME_ACTION_SEND) {
                sendMessage();
                return true;
            }
            return false;
        });
        box.addView(prompt);

        Button send = roundIcon("➤");
        send.setOnClickListener(v -> sendMessage());
        box.addView(send);
        return box;
    }

    private Button roundIcon(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextSize(17);
        b.setTextColor(Color.parseColor("#3557C9"));
        b.setBackground(makeRound("#F1F3F4", dp(22)));
        b.setAllCaps(false);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(44), dp(44));
        b.setLayoutParams(p);
        return b;
    }

    private Button textButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextSize(12);
        b.setTextColor(Color.parseColor("#3557C9"));
        b.setBackground(makeRound("#EDF2FF", dp(16)));
        b.setAllCaps(false);
        b.setPadding(dp(12), dp(7), dp(12), dp(7));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.setMargins(dp(8), 0, 0, 0);
        b.setLayoutParams(p);
        return b;
    }

    private void addWelcome() {
        TextView title = new TextView(this);
        title.setText("¿Qué vamos a crear?");
        title.setTextSize(28);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        title.setTextColor(Color.parseColor("#202124"));
        title.setGravity(Gravity.CENTER);
        title.setPadding(0, dp(28), 0, dp(10));
        chatList.addView(title);

        TextView sub = new TextView(this);
        sub.setText("Pregúntame, resume algo o crea una idea desde cero.");
        sub.setTextSize(14);
        sub.setGravity(Gravity.CENTER);
        sub.setTextColor(Color.parseColor("#5F6368"));
        sub.setPadding(dp(20), 0, dp(20), dp(22));
        chatList.addView(sub);
    }

    private void sendMessage() {
        String text = prompt.getText().toString().trim();
        if (TextUtils.isEmpty(text)) return;
        prompt.setText("");
        addUserBubble(text);
        addLucyBubble("Pensando...");
        network.execute(() -> {
            String reply = answer(text);
            ui.post(() -> replaceLastLucy(reply));
        });
    }

    private void addUserBubble(String text) {
        TextView bubble = bubble(text, "#E8F0FE", "#1F1F1F");
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.gravity = Gravity.END;
        p.setMargins(dp(50), dp(7), 0, dp(7));
        bubble.setLayoutParams(p);
        chatList.addView(bubble);
        scrollToBottom();
    }

    private void addLucyBubble(String text) {
        TextView bubble = bubble(text, "#FFFFFF", "#202124");
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.setMargins(0, dp(7), dp(35), dp(7));
        bubble.setLayoutParams(p);
        bubble.setTag("lucy");
        chatList.addView(bubble);
        scrollToBottom();
    }

    private void replaceLastLucy(String text) {
        for (int i = chatList.getChildCount() - 1; i >= 0; i--) {
            View v = chatList.getChildAt(i);
            if ("lucy".equals(v.getTag())) {
                ((TextView) v).setText(text);
                v.setTag(null);
                break;
            }
        }
        scrollToBottom();
    }

    private TextView bubble(String text, String bg, String fg) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextSize(15);
        t.setTextColor(Color.parseColor(fg));
        t.setPadding(dp(16), dp(12), dp(16), dp(12));
        t.setBackground(makeRound(bg, dp(18)));
        t.setLineSpacing(dp(2), 1f);
        t.setElevation(dp(1));
        return t;
    }

    private void scrollToBottom() {
        scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
    }

    private String answer(String text) {
        String m = text.toLowerCase(Locale.ROOT);
        if (m.contains("qué hora") || m.contains("que hora") || m.equals("hora"))
            return "Son las " + new SimpleDateFormat("h:mm a", new Locale("es", "ES")).format(new Date()) + ".";
        if (m.contains("qué fecha") || m.contains("que fecha") || m.contains("qué día"))
            return "Hoy es " + new SimpleDateFormat("EEEE d 'de' MMMM 'de' yyyy", new Locale("es", "ES")).format(new Date()) + ".";

        SharedPreferences p = prefs();
        String key = p.getString("gemini_key", "").trim();
        if (!key.isEmpty()) return callGemini(key, p.getString("gemini_model", "gemini-2.5-flash"), text);

        if (m.contains("whatsapp") || m.contains("leer chat") || m.contains("responder mensaje"))
            return "No puedo leer ni responder chats privados de WhatsApp por cuenta propia. Si me compartes el texto, puedo ayudarte a redactar una respuesta.";
        if (m.contains("contraseña") || m.contains("pin") || m.contains("código"))
            return "No puedo pedir ni guardar contraseñas, PINes ni códigos de acceso.";
        if (m.contains("abre ") || m.startsWith("abrir ")) {
            String app = text.replaceFirst("(?i)^(abre|abrir)\\s+", "").trim();
            Intent i = getPackageManager().getLaunchIntentForPackage(resolveApp(app));
            if (i != null) {
                ui.post(() -> startActivity(i));
                return "He abierto " + app + ".";
            }
            return "No encontré una app instalada llamada " + app + ".";
        }
        return "Estoy en modo local. Puedo decirte la hora, abrir apps instaladas y ayudarte con respuestas básicas. Para conversaciones completas, configura tu clave de Gemini en Ajustes.";
    }

    private String callGemini(String key, String model, String msg) {
        try {
            JSONObject body = new JSONObject();
            body.put("contents", new JSONArray().put(new JSONObject()
                .put("role", "user")
                .put("parts", new JSONArray().put(new JSONObject().put("text",
                    "Responde en español, con claridad y honestidad. " + msg)))));
            String url = "https://generativelanguage.googleapis.com/v1beta/models/" +
                Uri.encode(TextUtils.isEmpty(model) ? "gemini-2.5-flash" : model) +
                ":generateContent?key=" + Uri.encode(key);
            String raw = post(url, body.toString());
            JSONObject obj = new JSONObject(raw);
            return obj.getJSONArray("candidates").getJSONObject(0).getJSONObject("content")
                .getJSONArray("parts").getJSONObject(0).optString("text",
                    "Gemini no devolvió texto.");
        } catch (Exception e) {
            return "No pude conectar con Gemini. Revisa la clave, el modelo y la conexión.";
        }
    }

    private String post(String urlStr, String json) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(urlStr).openConnection();
        c.setRequestMethod("POST");
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setRequestProperty("Content-Type", "application/json");
        c.setDoOutput(true);
        try (OutputStream os = c.getOutputStream()) {
            os.write(json.getBytes(StandardCharsets.UTF_8));
        }
        InputStream is = c.getResponseCode() >= 400 ? c.getErrorStream() : c.getInputStream();
        BufferedReader r = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        if (c.getResponseCode() >= 400) throw new Exception("HTTP " + c.getResponseCode());
        return sb.toString();
    }

    private String resolveApp(String name) {
        String n = name.toLowerCase(Locale.ROOT);
        String[][] apps = {
            {"whatsapp", "com.whatsapp"}, {"telegram", "org.telegram.messenger"},
            {"spotify", "com.spotify.music"}, {"youtube", "com.google.android.youtube"},
            {"chrome", "com.android.chrome"}, {"instagram", "com.instagram.android"},
            {"ajustes", "com.android.settings"}, {"reloj", "com.google.android.deskclock"},
            {"mensajes", "com.google.android.apps.messaging"}, {"calendario", "com.google.android.calendar"},
            {"gmail", "com.google.android.gm"}, {"maps", "com.google.android.apps.maps"},
            {"cámara", "com.tcl.camera"}, {"camara", "com.tcl.camera"},
            {"fotos", "com.google.android.apps.photos"}, {"archivos", "com.google.android.apps.nbu.files"}
        };
        for (String[] app : apps) if (n.contains(app[0])) return app[1];
        for (android.content.pm.ApplicationInfo a : getPackageManager().getInstalledApplications(0)) {
            if (a.packageName.toLowerCase(Locale.ROOT).contains(n.replace(" ", ""))) return a.packageName;
        }
        return n;
    }

    private void showSettings() {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(20), dp(8), dp(20), dp(8));
        final EditText key = new EditText(this);
        key.setHint("Clave API de Gemini");
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        key.setText(prefs().getString("gemini_key", ""));
        final EditText model = new EditText(this);
        model.setHint("Modelo");
        model.setText(prefs().getString("gemini_model", "gemini-2.5-flash"));
        panel.addView(key);
        panel.addView(model);

        new AlertDialog.Builder(this)
            .setTitle("Ajustes")
            .setMessage("La clave se guarda solo en este teléfono.")
            .setView(panel)
            .setPositiveButton("Guardar", (d, w) -> {
                prefs().edit()
                    .putString("gemini_key", key.getText().toString().trim())
                    .putString("gemini_model", model.getText().toString().trim())
                    .apply();
                Toast.makeText(this, "Ajustes guardados", Toast.LENGTH_SHORT).show();
            })
            .setNegativeButton("Cancelar", null)
            .show();
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    private void startBackgroundService() {
        Intent service = new Intent(this, LucyForegroundService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(service);
        } else {
            startService(service);
        }
    }

    private void startVoice() {
        Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "es-ES")
            .putExtra(RecognizerIntent.EXTRA_PROMPT, "Habla con Lucy");
        try {
            startActivityForResult(i, REQ_VOICE);
        } catch (Exception e) {
            Toast.makeText(this, "El micrófono no está disponible", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_VOICE && resultCode == RESULT_OK && data != null) {
            ArrayList<String> results = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (results != null && !results.isEmpty()) {
                prompt.setText(results.get(0));
                sendMessage();
            }
        }
    }

    private GradientDrawable makeRound(String color, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(Color.parseColor(color));
        d.setCornerRadius(radius);
        return d;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
