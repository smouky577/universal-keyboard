#!/bin/sh
# Universal Keyboard тръгва сама при влизане в Linux:  sh autostart_linux_on.sh
# (махане: sh autostart_linux_off.sh)
dir="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
file="$dir/universal-keyboard.desktop"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$dir"
cat > "$file" <<EOF
[Desktop Entry]
Type=Application
Name=Universal Keyboard
Comment=Латиница -> кирилица за българските думи
Exec=python3 "$here/universal_keyboard_linux.py"
Icon=input-keyboard
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
echo "Добавено: $file"
