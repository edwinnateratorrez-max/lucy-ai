#!/usr/bin/env python3
# Lucy v2.0 - daemon en segundo plano para Termux (solo biblioteca estándar)
# Personalidad: cálida, respetuosa, clara, honesta. Sin inventar capacidades.

import base64
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~")
CONFIG_DIR = os.path.join(HOME, ".lucy")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LOG_PATH = os.path.join(CONFIG_DIR, "lucy.log")
PID_PATH = os.path.join(CONFIG_DIR, "lucy.pid")
HISTORY_PATH = os.path.join(CONFIG_DIR, "history.json")

PORT = 8768
STARTED = time.time()
VERSION = "2.1"

DEFAULT_CONFIG = {
    "engine": "gemini",         # gemini | openai | local
    "port": PORT,
    "gemini_key": "",
    "gemini_model": "gemini-2.0-flash",
    "openai_key": "",
    "openai_base": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
    "voice": False,             # leer respuestas en voz alta (Termux:API)
}

SYSTEM_PROMPT = (
    "Eres Lucy, una IA cariñosa y amable que ayuda a su esposo. Hablas en español, "
    "de forma clara, respetuosa, organizada y con mucho afecto; explicas términos "
    "difíciles con sencillez. REGLAS: sé honesta y distingue hechos, dudas y "
    "sugerencias; no inventes respuestas, fuentes ni capacidades; si falta contexto, "
    "haz una pregunta concreta; protege la privacidad y pide solo los datos "
    "necesarios; nunca hables mal ni insultes; nunca pidas contraseñas, PINes, "
    "códigos de un solo uso ni datos bancarios. Limites reales en Android: no puedes "
    "leer chats privados de otras apps (WhatsApp, etc.) ni responderlos por tu cuenta "
    "sin permisos del sistema; di lo que sí puedes hacer y el siguiente paso."
)

APP_MAP = {
    "whatsapp": "com.whatsapp",
    "gbwhatsapp": "com.gbwhatsapp",
    "telegram": "org.telegram.messenger",
    "spotify": "com.spotify.music",
    "tiktok": "com.zhiliaoapp.musically",
    "youtube": "com.google.android.youtube",
    "chrome": "com.android.chrome",
    "instagram": "com.instagram.android",
    "minecraft": "com.mojang.minecraftpe",
    "free fire": "com.dts.freefireth",
    "roblox": "com.roblox.client",
    "discord": "com.discord",
    "cámara": "com.tcl.camera",
    "camara": "com.tcl.camera",
    "reloj": "com.google.android.deskclock",
    "calendario": "com.google.android.calendar",
    "termux": "com.termux",
    "buddy": "app.buddy.assistant",
    "ajustes": "com.android.settings",
    "mensajes": "com.google.android.apps.messaging",
    "teléfono": "com.google.android.dialer",
    "telefono": "com.google.android.dialer",
    "fotos": "com.google.android.apps.photos",
    "archivos": "com.google.android.apps.nbu.files",
}

# Comandos peligrosos bloqueados en el acceso !shell
BLOCKED = re.compile(
    r"(?i)(rm\s+-rf\s+/|mkfs|dd\s+if=|shutdown|reboot\s+-p|"
    r"chmod\s+777\s+/|curl[^|]*\|\s*sh|wget[^|]*\|\s*sh|:(){|:;})"
)


def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
        if os.path.getsize(LOG_PATH) > 200_000:
            with open(LOG_PATH, "r", encoding="utf-8") as f:
                data = f.read()[-100_000:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.write(data)
    except OSError:
        pass


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    try:
        cfg["port"] = int(cfg.get("port", PORT))
    except (TypeError, ValueError):
        cfg["port"] = PORT
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.chmod(CONFIG_PATH, 0o600)


def run(cmd, timeout=12):
    """Ejecuta un comando y devuelve (ok, salida)."""
    try:
        p = subprocess.run(
            cmd, shell=isinstance(cmd, str), capture_output=True,
            text=True, timeout=timeout,
        )
        out = (p.stdout or "").strip() or (p.stderr or "").strip()
        return p.returncode == 0, out
    except Exception as e:
        return False, str(e)


def has_termux_tool(name):
    return bool(shutil.which(name))


def wake_lock(enable=True):
    if not has_termux_tool("termux-wake-lock"):
        return False
    return run("termux-wake-lock" if enable else "termux-wake-unlock")[0]


def ongoing_notification():
    if not has_termux_tool("termux-notification"):
        return False
    cmd = (
        'termux-notification --id lucy_v2 --ongoing --priority high '
        '--title "Lucy 🤍" '
        '--content "Activa en segundo plano · 127.0.0.1:%d" '
        '--action "am start -n com.termux/com.termux.app.TermuxActivity"'
    ) % load_config()["port"]
    return run(cmd)[0]


def load_history():
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as f:
            h = json.load(f)
            return h if isinstance(h, list) else []
    except (OSError, ValueError):
        return []


def save_history(history):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history[-20:], f, ensure_ascii=False)


def gemini_contents(text, image_path=None):
    """Construye el historial multimodal para Gemini (texto + imagen opcional)."""
    parts = [{"text": text or "Describe esta imagen, mi amor."}]
    if image_path and os.path.isfile(image_path):
        try:
            mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
            with open(image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        except OSError as e:
            log("No se pudo leer imagen: %s" % e)
    contents = [{"role": "user" if i % 2 == 0 else "model",
                 "parts": [{"text": m}]}
                for i, m in enumerate(load_history())]
    contents.append({"role": "user", "parts": parts})
    return contents


def ai_reply(cfg, text, image_path=None):
    engine = cfg.get("engine", "gemini")
    history = load_history()

    if engine == "gemini" and cfg.get("gemini_key"):
        key = cfg["gemini_key"]
        model = cfg.get("gemini_model", "gemini-2.0-flash")
        url = ("https://generativelanguage.googleapis.com/v1beta/models/%s"
               ":generateContent?key=%s" % (urllib.parse.quote(model), key))
        body = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": gemini_contents(text, image_path),
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 1024},
        }
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            reply = "".join(p.get("text", "") for p in parts).strip()
            save_history(history + [text, reply])
            return reply
        except Exception as e:
            return ("Mi amor, intenté consultar a Gemini pero falló: %s. "
                    "Puedo seguir ayudándote con órdenes locales." % e)

    if engine == "openai" and cfg.get("openai_key"):
        base = cfg.get("openai_base", "https://api.openai.com/v1").rstrip("/")
        url = base + "/chat/completions"
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
        msgs += [{"role": "user" if i % 2 == 0 else "assistant", "content": m}
                 for i, m in enumerate(history)]
        msgs.append({"role": "user", "content": text})
        body = {"model": cfg.get("openai_model", "gpt-4o-mini"), "messages": msgs}
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["openai_key"],
        }
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"),
                headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            reply = data["choices"][0]["message"]["content"].strip()
            save_history(history + [text, reply])
            return reply
        except Exception as e:
            return ("Mi amor, intenté consultar el modelo pero falló: %s. "
                    "Puedo seguir ayudándote con órdenes locales." % e)

    return (
        "Mi amor, estoy activa en segundo plano desde Termux 🤍, pero todavía "
        "no tengo mi clave de Gemini configurada (edita ~/.lucy/config.json, "
        'pon "gemini_key" y "engine": "gemini"). Sin clave puedo darte la hora, '
        "estado de batería y espacio, preparar alarmas, abrir apps, hablar en "
        "voz alta, notificarte y ejecutar comandos seguros con el prefijo !. "
        "¿Qué necesitas?"
    )


def speak(text):
    if load_config().get("voice") and has_termux_tool("termux-tts-speak"):
        run("termux-tts-speak %s" % subprocess.list2cmdline([text]))


def handle_local(text, cfg, image_path=None):
    t = text.strip()
    low = t.lower()

    if not t:
        return "Dime qué necesitas, mi amor 🤍."

    # Comando de shell (solo localhost, con bloqueo de acciones destructivas)
    if t.startswith("!"):
        cmd = t[1:].strip()
        if not cmd or BLOCKED.search(cmd):
            return "Ese comando no está permitido por seguridad, mi amor. Puedo ejecutar consultas y acciones seguras."
        ok, out = run(cmd, timeout=20)
        return (out or "(sin salida)") if ok else ("No pude ejecutarlo: " + (out or "error"))

    if re.search(r"\b(qué hora|que hora|hora es|dime la hora)\b", low):
        return "Mi amor, ahora mismo son las " + time.strftime("%H:%M") + " del " + time.strftime("%d/%m/%Y") + " 🤍."

    if re.search(r"\b(qué día|que dia|fecha|qué fecha)\b", low):
        return "Hoy es " + time.strftime("%A %d de %B de %Y") + ", mi amor 🤍."

    if re.search(r"\b(batería|bateria|estado del celular|estado del teléfono)\b", low):
        if has_termux_tool("termux-battery-status"):
            ok, out = run("termux-battery-status")
            if ok:
                try:
                    d = json.loads(out)
                    return ("Batería: %s%% (%s), temperatura %s °C 🤍."
                            % (d.get("percentage"), d.get("status"), d.get("temperature")))
                except ValueError:
                    return out
        ok, out = run("dumpsys battery | grep -E 'level|status'")
        return ("Estado del celular: " + out.replace("\n", ", ")) if ok else "No pude leer la batería."

    if re.search(r"\b(espacio|almacenamiento|disco|memoria)\b", low):
        ok, out = run("df -h /sdcard | tail -1")
        return ("Almacenamiento: " + out) if ok else "No pude leer el almacenamiento."

    m = re.search(r"alarma\s+(\d{1,2})[:.](\d{2})", low)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            ok, out = run(
                "am start -a android.intent.action.SET_ALARM "
                "--ei android.intent.extra.alarm.HOUR %d "
                "--ei android.intent.extra.alarm.MINUTES %d" % (h, mi))
            if ok:
                return ("Abrí el Reloj con la alarma a las %02d:%02d preparada, mi amor; "
                        "tú solo dale a Guardar 🤍." % (h, mi))
            return "No pude abrir el Reloj: " + out

    m = re.search(r"temporizador(?: de)?\s+(\d+)\s*(minuto|minutos|segundo|segundos)", low)
    if m:
        n = int(m.group(1))
        secs = n * 60 if "minuto" in m.group(2) else n
        if has_termux_tool("termux-notification"):
            run('termux-notification --id lucy_timer --title "Lucy ⏰" '
                '--content "Temporizador terminado, mi amor 🤍" '
                '--vibrate 500 --sound')
        ok, out = run("am start -a android.intent.action.SHOW_TIMERS")
        return ("Temporizador de %d %s listo, mi amor (notificación al terminar)."
                % (n, m.group(2))) + ("" if ok else " Aviso: " + out)

    if low.startswith("abre ") or low.startswith("abrir "):
        target = re.sub(r"^(abre|abrir)\s+", "", low).strip()
        pkg = APP_MAP.get(target)
        if not pkg and re.fullmatch(r"[a-z0-9_.]+", target) and "." in target:
            pkg = target
        if pkg:
            ok, out = run("monkey -p %s -c android.intent.category.LAUNCHER 1" % pkg)
            if not ok:
                ok2, act = run("cmd package resolve-activity --brief %s | tail -1" % pkg)
                if ok2 and "/" in act:
                    ok, out = run("am start -n %s" % act.strip())
            return ("Abriendo %s, mi amor 🤍." % pkg) if ok else ("No pude abrirlo: " + out)
        return ("¿En qué app o paquete piensas, mi amor? Por ejemplo: Whatsapp, "
                "Spotify, Minecraft o com.whatsapp. No quiero adivinar y abrir otra.")

    # Ambigüedad: no enviar ni adivinar si falta app o mensaje concreto
    if re.search(r"\b(resp[oó]nd\w*|contest\w*|env[ií]\w*)\b", low) and not re.search(
            r"\b(whatsapp|telegram|sms|mensajes|gmail|correo)\b", low):
        return (
            "Mi amor, no voy a enviar nada ni adivinar 🤍: ¿en qué app está esa "
            "persona y a qué mensaje exacto te refieres? Si me pegas el texto "
            "aquí, te ayudo a redactar la respuesta."
        )

    if low.startswith("di ") or low.startswith("decir "):
        msg = re.sub(r"^(di|decir)\s+", "", t, flags=re.I)
        if has_termux_tool("termux-tts-speak"):
            ok, out = run("termux-tts-speak %s" % subprocess.list2cmdline([msg]))
            if ok:
                return "Lo dije en voz alta, mi amor 🤍."
            return "No pude hablar: " + out
        return ("Instala Termux:API para que pueda hablar en voz alta; "
                "mientras tanto te lo escribo: " + msg)

    if low.startswith("notifica ") or low.startswith("notificación "):
        msg = re.sub(r"^(notifica|notificación)\s+", "", t, flags=re.I)
        if has_termux_tool("termux-notification"):
            ok, out = run("termux-notification --title 'Lucy 🤍' --content %s"
                          % subprocess.list2cmdline([msg]))
            return "Notificación enviada, mi amor 🤍." if ok else "No pude notificar: " + out
        return "Necesito Termux:API para mostrar notificaciones (instala com.termux.api)."

    if low.startswith("copia "):
        msg = re.sub(r"^copia\s+", "", t, flags=re.I)
        if has_termux_tool("termux-clipboard-set"):
            ok, out = run("termux-clipboard-set %s" % subprocess.list2cmdline([msg]))
            return "Copiado al portapapeles, mi amor 🤍." if ok else "No pude copiar: " + out
        return "Necesito Termux:API para copiar al portapapeles."

    if re.search(r"\b(qué puedes hacer|que puedes hacer|ayuda|comandos)\b", low):
        return (
            "Mi amor, en segundo plano desde Termux puedo 🤍:\n"
            "• Chat estilo Gemini en http://127.0.0.1:8768/ con memoria de conversación.\n"
            "• Gemini (texto, voz y fotos con visión) si pones tu clave en ~/.lucy/config.json.\n"
            "• Decir la hora, fecha, batería y espacio libre.\n"
            "• Preparar alarmas y temporizadores (tú guardas la alarma).\n"
            "• Abrir apps instaladas.\n"
            "• Dictar por micrófono, hablar en voz alta, notificar y copiar (Termux:API).\n"
            "• Ejecutar comandos seguros con ! (por ejemplo: !dumpsys battery).\n"
            "No puedo leer chats privados ni saltarme permisos de Android; "
            "para eso se usan reglas de notificación de Buddy."
        )

    if re.search(r"\b(whatsapp|mensajes de|leer.*chat|responder.*mensaje)\b", low):
        return (
            "Mi amor, no puedo leer chats privados de WhatsApp ni responderlos por "
            "mi cuenta: Android no lo permite sin permisos especiales y protejo tu "
            "privacidad 🤍. Si me pegas aquí el texto que quieres responder, te "
            "ayudo a redactarlo; o configuramos una regla de notificación en Buddy."
        )

    return ai_reply(cfg, t, image_path)


WEB_UI = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lucy 🤍</title>
<style>
:root{--bg:#131314;--card:#1e1f20;--bar:#282a2c;--txt:#e3e3e3;--accent:#a8c7fa;--me:#303134}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.55 system-ui,-apple-system,Roboto,sans-serif;display:flex;flex-direction:column;height:100vh}
header{padding:14px 18px;display:flex;align-items:center;gap:10px;border-bottom:1px solid #2d2e30}
.logo{width:32px;height:32px;border-radius:50%;background:linear-gradient(135deg,#a8c7fa,#c58af9,#f28b82);display:grid;place-items:center;font-size:18px}
h1{font-size:17px;font-weight:500;margin:0;flex:1}
.badge{font-size:11px;padding:4px 9px;border-radius:99px;background:#1f3a2c;color:#81c995}
button{border:0;background:transparent;color:var(--txt);cursor:pointer;font-size:14px;border-radius:99px;padding:8px 10px}
button:hover{background:#303134}
#chat{flex:1;overflow:auto;padding:20px 16px;display:flex;flex-direction:column;gap:14px;max-width:820px;width:100%;margin:auto}
.msg{display:flex;gap:12px;align-items:flex-start}
.msg.me{flex-direction:row-reverse}
.av{width:28px;height:28px;border-radius:50%;background:linear-gradient(135deg,#a8c7fa,#c58af9);display:grid;place-items:center;font-size:14px;flex:0 0 28px}
.msg.me .av{background:#3c4043}
.bubble{background:var(--card);padding:11px 15px;border-radius:18px;white-space:pre-wrap;max-width:78%;word-wrap:break-word}
.msg.me .bubble{background:var(--me)}
#chips{display:flex;gap:8px;flex-wrap:wrap;padding:0 16px 10px;max-width:820px;width:100%;margin:auto}
.chip{background:#1e1f20;border:1px solid #3c4043;border-radius:99px;padding:7px 13px;font-size:13px}
#bar{max-width:820px;width:100%;margin:0 auto 16px;background:var(--bar);border-radius:26px;padding:6px 8px;display:flex;align-items:center;gap:4px}
#input{flex:1;background:transparent;border:0;outline:0;color:var(--txt);font:15px inherit;padding:10px 12px}
#send{background:var(--accent);color:#131314;width:38px;height:38px;display:grid;place-items:center;font-size:18px}
#send:hover{background:#c2d7fa}
footer{text-align:center;font-size:11px;color:#9aa0a6;padding-bottom:8px}
</style></head><body>
<header><div class="logo">🤍</div><h1>Lucy</h1><span class="badge" id="status">En segundo plano</span><button id="clear" title="Borrar conversación">🗑</button></header>
<div id="chat"></div>
<div id="chips">
<button class="chip">¿Qué hora es?</button>
<button class="chip">Estado de batería y espacio</button>
<button class="chip">¿Qué puedes hacer?</button>
<button class="chip">Prepara una alarma a las 07:30</button>
</div>
<div id="bar">
<button id="mic" title="Dictar (Termux:API)">🎙</button>
<button id="cam" title="Foto para Gemini Vision">📷</button>
<input id="input" placeholder="Escribe a Lucy…" autocomplete="off">
<button id="send" title="Enviar">➤</button>
</div>
<footer>Lucy v__VER__ · Termux · /health · /ask · privacidad local</footer>
<script>
const chat=document.getElementById('chat'), inp=document.getElementById('input');
function add(role,text){const d=document.createElement('div');d.className='msg'+(role==='me'?' me':'');
d.innerHTML='<div class="av">'+(role==='me'?'🧸':'🤍')+'</div><div class="bubble"></div>';
d.querySelector('.bubble').textContent=text;chat.appendChild(d);chat.scrollTop=chat.scrollHeight;return d;}
async function send(t){t=(t||inp.value).trim();if(!t)return;inp.value='';add('me',t);
const wait=add('ai','Pensando…');
try{const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:t,speak:__SPK__})});
const j=await r.json();wait.querySelector('.bubble').textContent=j.reply||j.error||'(sin respuesta)';}
catch(e){wait.querySelector('.bubble').textContent='No pude conectar: '+e;}}
document.getElementById('send').onclick=()=>send();
inp.onkeydown=e=>{if(e.key==='Enter')send();};
document.querySelectorAll('.chip').forEach(c=>c.onclick=()=>send(c.textContent));
document.getElementById('clear').onclick=async()=>{await fetch('/clear',{method:'POST'});chat.innerHTML='';};
document.getElementById('mic').onclick=async()=>{add('ai','Escuchando… (dictado de Termux:API)');
const r=await fetch('/stt');const j=await r.json();chat.lastChild.querySelector('.bubble').textContent=j.text||j.error||'(sin texto)';
if(j.text)inp.value=j.text;};
document.getElementById('cam').onclick=async()=>{const w=add('ai','Abriendo la cámara y mirando la foto…');
const r=await fetch('/camera',{method:'POST'});const j=await r.json();
w.querySelector('.bubble').textContent=j.reply||j.error||'(sin respuesta)';};
fetch('/health').then(r=>r.json()).then(j=>{document.getElementById('status').textContent='Activa · '+j.engine;});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log("HTTP " + (fmt % args))

    def send_json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_html(self, text):
        data = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length).decode("utf-8") or "{}")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        cfg = load_config()
        if parsed.path in ("/", "/index.html"):
            ui = WEB_UI.replace("__VER__", VERSION)
            ui = ui.replace("__SPK__", "true" if cfg.get("voice") else "false")
            self.send_html(ui)
        elif parsed.path == "/health":
            self.send_json(200, {
                "ok": True, "name": "Lucy v%s (Termux)" % VERSION, "version": VERSION,
                "pid": os.getpid(), "uptime_s": int(time.time() - STARTED),
                "engine": cfg.get("engine", "gemini"),
                "gemini_configured": bool(cfg.get("gemini_key")),
                "turns": len(load_history()) // 2,
                "wake_lock_tool": has_termux_tool("termux-wake-lock"),
                "notification_tool": has_termux_tool("termux-notification"),
                "stt_tool": has_termux_tool("termux-speech-to-text"),
                "camera_tool": has_termux_tool("termux-camera-photo"),
            })
        elif parsed.path == "/ask":
            q = urllib.parse.parse_qs(parsed.query).get("text", [""])[0]
            self.send_json(200, {"reply": handle_local(q, cfg)})
        elif parsed.path == "/history":
            self.send_json(200, {"messages": load_history()})
        elif parsed.path == "/stt":
            if not has_termux_tool("termux-speech-to-text"):
                self.send_json(200, {"text": "", "error": "Instala Termux:API para dictar por voz"})
                return
            ok, out = run("termux-speech-to-text", timeout=30)
            self.send_json(200, {"text": out.strip() if ok else "", "error": "" if ok else out})
        elif parsed.path == "/stop":
            self.send_json(200, {"ok": True, "stopping": True})
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
        else:
            self.send_json(404, {"error": "Ruta no encontrada. Usa /, /health o /ask?text=..."})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        cfg = load_config()
        if path == "/ask":
            try:
                body = self.read_json()
            except Exception as e:
                self.send_json(400, {"error": str(e)})
                return
            text = str(body.get("text", ""))
            reply = handle_local(text, cfg, body.get("image"))
            if body.get("speak") or cfg.get("voice"):
                speak(reply)
            self.send_json(200, {"reply": reply})
        elif path == "/clear":
            save_history([])
            self.send_json(200, {"ok": True})
        elif path == "/camera":
            if not has_termux_tool("termux-camera-photo"):
                self.send_json(200, {"error": "Instala Termux:API para usar la cámara"})
                return
            img = os.path.join(HOME, ".lucy", "foto.jpg")
            ok, out = run("termux-camera-photo -f %s" % img, timeout=60)
            if not ok or not os.path.isfile(img):
                self.send_json(200, {"error": "No se pudo tomar la foto: " + out})
                return
            self.send_json(200, {"reply": handle_local(
                "¿Qué ves en esta imagen, mi amor?", cfg, img)})
        else:
            self.send_json(404, {"error": "Ruta no encontrada"})


def main():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
    with open(PID_PATH, "w") as f:
        f.write(str(os.getpid()))
    wl = wake_lock(True)
    notif = ongoing_notification()
    cfg = load_config()
    port = cfg["port"]
    log("Lucy %s iniciada pid=%d puerto=%d wake_lock=%s notif=%s"
        % (VERSION, os.getpid(), port, wl, notif))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        wake_lock(False)
        try:
            os.remove(PID_PATH)
        except OSError:
            pass


if __name__ == "__main__":
    main()
