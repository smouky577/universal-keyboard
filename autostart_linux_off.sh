#!/bin/sh
# Universal Keyboard вече не тръгва сама при влизане в Linux:  sh autostart_linux_off.sh
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/universal-keyboard.desktop"
echo "Махнато от автоматичното стартиране."
