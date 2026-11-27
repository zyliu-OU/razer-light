#!/bin/sh
# Install the keyboard-brightness LED daemon. Run with sudo.
set -e
cd "$(dirname "$0")"
install -m 755 ../razer_static.py /usr/local/bin/razer_static.py
install -m 755 razer_kbd_backlight.py /usr/local/bin/razer_kbd_backlight.py
install -m 644 razer-kbd-backlight.service /etc/systemd/system/razer-kbd-backlight.service
echo uleds > /etc/modules-load.d/razer-kbd-backlight.conf
systemctl disable razer-kbd-backlight.service 2>/dev/null || true
systemctl daemon-reload
systemctl enable --now razer-kbd-backlight.service
systemctl restart razer-kbd-backlight.service
sleep 2
systemctl status --no-pager razer-kbd-backlight.service
