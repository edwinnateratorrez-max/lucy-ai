#!/data/data/com.termux/files/usr/bin/bash
# Lucy v2.0 - instalador dentro de Termux
set -e
DIR="$HOME/lucy-termux"
mkdir -p "$HOME/.lucy" "$HOME/.termux/boot"

echo "==> Instalando dependencias de Termux (python3, curl, openssh, termux-api, termux-boot)"
pkg install -y python3 curl openssh termux-api termux-boot || true

echo "==> Copiando Lucy v2.0 a $DIR"
mkdir -p "$DIR"
cp -f "$(dirname "$0")/lucy.py" "$DIR/lucy.py"
cp -f "$(dirname "$0")/lucyctl" "$DIR/lucyctl"
chmod +x "$DIR/lucy.py" "$DIR/lucyctl"
ln -sf "$DIR/lucyctl" "$PREFIX/bin/lucyctl"

if [ ! -f "$HOME/.lucy/config.json" ]; then
  cat > "$HOME/.lucy/config.json" <<'EOF'
{
  "engine": "gemini",
  "port": 8768,
  "gemini_key": "",
  "gemini_model": "gemini-2.0-flash",
  "openai_key": "",
  "openai_base": "https://api.openai.com/v1",
  "openai_model": "gpt-4o-mini",
  "voice": false
}
EOF
  chmod 600 "$HOME/.lucy/config.json"
fi

# Arranque automático al iniciar el teléfono (requiere app Termux:Boot instalada)
cat > "$HOME/.termux/boot/lucy.sh" <<'EOF'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
nohup python3 "$HOME/lucy-termux/lucy.py" >> "$HOME/.lucy/stdout.log" 2>&1 &
EOF
chmod +x "$HOME/.termux/boot/lucy.sh"

echo "==> Iniciando Lucy en segundo plano"
"$DIR/lucyctl" start
echo
echo "Listo 🤍  Prueba: lucyctl status   |   lucyctl ask 'qué hora es'"
echo "Para IA con clave: edita ~/.lucy/config.json (engine gemini u openai)"
