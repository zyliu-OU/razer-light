#!/bin/sh
# Install the brightness sync as a *user* service (no sudo needed).
set -e
cd "$(dirname "$0")"
install -Dm 755 razer_brightness_sync.py "$HOME/.local/bin/razer_brightness_sync.py"
install -Dm 644 razer-brightness-sync.service "$HOME/.config/systemd/user/razer-brightness-sync.service"
systemctl --user daemon-reload
systemctl --user enable --now razer-brightness-sync.service
systemctl --user status --no-pager razer-brightness-sync.service
