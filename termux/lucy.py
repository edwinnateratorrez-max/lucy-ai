#!/usr/bin/env python3
# Lucy v2.0 - daemon en segundo plano para Termux (solo biblioteca estándar)
# Personalidad: cálida, respetuosa, clara, honesta. Sin inventar capacidades.

import json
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

PORT = 8768
STARTED = time.time()
VERSION = "2.0"

DEFAULT_CONFIG = {
    "engine": "local",          # local | gemini | openai
    "port": PORT,
    "gemini_key": "",
    "gemini_model": "gemini-2.0-flash",
    "openai_key": "",
    "openai_base": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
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


def ai_reply(cfg, text):
    engine = cfg.get("engine", "local")
    if engine == "gemini" and cfg.get("gemini_key"):
        key = cfg["gemini_key"]
        model = cfg.get("gemini_model", "gemini-2.0-flash")
        url = ("https://generativelanguage.googleapis.com/v1beta/models/%s"
               ":generateContent?key=%s" % (urllib.parse.quote(model), key))
        body = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": text}]}],
        }
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception as e:
            return ("Mi amor, intenté consultar a Gemini pero falló: %s. "
                    "Puedo seguir ayudándote con órdenes locales." % e)

    if engine == "openai" and cfg.get("openai_key"):
        base = cfg.get("openai_base", "https://api.openai.com/v1").rstrip("/")
        url = base + "/chat/completions"
        body = {
            "model": cfg.get("openai_model", "gpt-4o-mini"),
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["openai_key"],
        }
        try:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode("utf-8"),
                headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            return ("Mi amor, intenté consultar el modelo pero falló: %s. "
                    "Puedo seguir ayudándote con órdenes locales." % e)

    return (
        "Mi amor, estoy activa en segundo plano desde Termux 🤍, pero todavía "
        "no tengo una clave de IA configurada (Ajustes: ~/.lucy/config.json, "
        'engine "gemini" u "openai"). Mientras tanto puedo darte la hora, '
        "estado de batería y espacio, preparar alarmas, abrir apps, hablar en "
        "voz alta, notificarte y ejecutar comandos seguros con el prefijo !. "
        "¿Qué necesitas?"
    )


def handle_local(text, cfg):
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
    if re.search(r"\b(respon(?:de|der)|contesta|env[ií]a)\b", low) and not re.search(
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
            "• Decir la hora, fecha, batería y espacio libre.\n"
            "• Preparar alarmas y temporizadores (tú guardas la alarma).\n"
            "• Abrir apps instaladas.\n"
            "• Hablar en voz alta, notificar y copiar (con Termux:API).\n"
            "• Ejecutar comandos seguros con ! (por ejemplo: !dumpsys battery).\n"
            "• Responder con IA si configuras tu clave en ~/.lucy/config.json.\n"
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

    return ai_reply(cfg, t)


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

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        cfg = load_config()
        if parsed.path == "/health":
            self.send_json(200, {
                "ok": True, "name": "Lucy v2.0 (Termux)", "version": VERSION,
                "pid": os.getpid(), "uptime_s": int(time.time() - STARTED),
                "engine": cfg.get("engine", "local"),
                "wake_lock_tool": has_termux_tool("termux-wake-lock"),
                "notification_tool": has_termux_tool("termux-notification"),
            })
        elif parsed.path == "/ask":
            q = urllib.parse.parse_qs(parsed.query).get("text", [""])[0]
            self.send_json(200, {"reply": handle_local(q, cfg)})
        elif parsed.path == "/stop":
            self.send_json(200, {"ok": True, "stopping": True})
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
        else:
            self.send_json(404, {"error": "Ruta no encontrada. Usa /health o /ask?text=..."})

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/ask":
            self.send_json(404, {"error": "Ruta no encontrada"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            text = str(body.get("text", ""))
        except Exception as e:
            self.send_json(400, {"error": str(e)})
            return
        self.send_json(200, {"reply": handle_local(text, load_config())})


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
