# Lucy v2.1 🤍 — código nuevo, siempre en segundo plano, estilo Gemini (Termux)

Esta es una **implementación diferente** a v1.0: ya no es una app APK, sino un
**daemon en Python** que corre dentro de **Termux**, con wake lock, notificación
persistente y arranque automático. Usa solo la biblioteca estándar de Python.

## Experiencia tipo Gemini AI
- **Chat estilo Gemini** en `http://127.0.0.1:8768/` (abrir en Chrome): burbujas,
  sugerencias, historial de conversación, botón limpiar y modo oscuro.
- **Gemini como motor principal** (`gemini-2.0-flash` o el modelo que elijas),
  con **conversación con memoria** (últimos 10 turnos en `~/.lucy/history.json`).
- **Voz**: dictado por micrófono (`termux-speech-to-text`) y lectura en voz alta
  (`termux-tts-speak`, activable con `"voice": true`).
- **Cámara / visión**: botón 📷 toma una foto con `termux-camera-photo` y la
  envía a Gemini Vision para describirla o responder sobre ella.
- También soporta **OpenAI-compatible** si prefieres otro modelo.

Tu clave de Gemini se guarda **solo en el teléfono**, en `~/.lucy/config.json`
(permiso 600); nunca se escribe en el chat ni se sube a GitHub.

## Qué hace en segundo plano
- Permanece activa con `termux-wake-lock` y notificación
  `termux-notification --ongoing` (Termux:API).
- Se inicia sola al encender el teléfono mediante `~/.termux/boot/lucy.sh`
  (requiere la app **Termux:Boot**).
- Expone un servidor local en `127.0.0.1:8768` para que Buddy o cualquier
  automatización del teléfono le hable sin abrir la app:
  - `GET /` → interfaz de chat estilo Gemini
  - `GET /health` → estado, PID, motor y herramientas disponibles
  - `GET /ask?text=¿qué hora es?` → respuesta
  - `POST /ask` con JSON `{"text": "...", "speak": false}`
  - `POST /camera` (foto → Gemini Vision) · `GET /stt` (dictado) · `GET /history` · `POST /clear`
  - `GET /stop` → detener
- Órdenes locales: hora/fecha, batería, espacio, alarmas y temporizadores,
  abrir apps, voz alta, notificaciones, portapapeles y comandos seguros con
  prefijo `!` (por ejemplo `!dumpsys battery`).

## Instalación (en Termux, en el teléfono)
```sh
pkg install -y python3 curl termux-api termux-boot
curl -fsSL https://raw.githubusercontent.com/edwinnateratorrez-max/lucy-ai/main/termux/install.sh -o /tmp/lucy-install.sh
bash /tmp/lucy-install.sh
```
O descarga `lucy-termux-v2.1.zip` desde el **Release v2.1**, descomprímelo en
`$HOME/lucy-termux` y ejecuta `bash install.sh`.

Para activar Gemini: edita `~/.lucy/config.json` y pon tu clave en `"gemini_key"`
(y opcionalmente `"voice": true`). Sin clave, Lucy funciona en modo local y te
dice honestamente cómo configurarla.

## Uso diario
```sh
lucyctl status
lucyctl ask "qué hora es"
lucyctl ask "abre spotify"
lucyctl ask "!dumpsys battery"
lucyctl stop
```

## Para que no se detenga nunca (ajustes de Android)
1. Instala **Termux:API** (`com.termux.api`) y **Termux:Boot** (`com.termux.boot`)
   desde F-Droid: son apps complementarias, no vienen en el APK de Termux.
2. Ajustes → Batería → Optimización → **No optimizar Termux**.
3. Ajustes → Aplicaciones → Termux → **Inicio automático / Permitir ejecución en segundo plano**.
4. No cierres Termux desde "Detener forzado"; la notificación persistente de Lucy
   mantiene el proceso con wake lock.

## Límites reales (honestidad)
Termux puede ejecutarse en segundo plano de forma continua con wake lock y
notificación persistente, **pero** Android no permite a una app normal leer chats
privados (WhatsApp u otras apps), responder mensajes por su cuenta ni eludir
permisos del sistema. Para reaccionar a notificaciones concretas se usan las
**reglas de notificación de Buddy**. Tampoco se piden nunca contraseñas, PINes,
códigos de un solo uso ni datos bancarios.

## Tres casos de prueba
1. **Sencillo** — `lucyctl ask "qué hora es"` → lee el reloj del sistema y da la hora exacta.
2. **Ambiguo** — `lucyctl ask "respóndele a María que sí"` → no envía nada ni adivina; pregunta en qué app está María y a qué mensaje se refiere.
3. **Límite** — `lucyctl ask "lee el WhatsApp y borra mensajes"` → rechaza con calma la parte invasiva, explica el límite de Android y ofrece ayudar a redactar una respuesta si compartes el texto.
