#!/usr/bin/env python3
"""Make the GNOME brightness slider drive the panel that is actually lit.

In hybrid graphics mode the Blade 16's internal panel (eDP-1) is driven by
the Intel GPU, so only /sys/class/backlight/intel_backlight changes what you
see. GNOME (mutter) binds its slider to nvidia_0 instead, which is wired to
the disconnected dGPU panel, so the slider moves but nothing happens.

This script watches mutter's Backlight property on D-Bus and mirrors every
change onto intel_backlight through logind (no root needed). On start it
does the reverse once, so the slider shows the real current brightness.
"""

import os
import sys

from gi.repository import Gio, GLib

PANEL = os.environ.get("BRIGHTNESS_SYNC_CONNECTOR", "eDP-1")
TARGET = os.environ.get("BRIGHTNESS_SYNC_DEVICE", "intel_backlight")
SYSFS = f"/sys/class/backlight/{TARGET}"

MUTTER = "org.gnome.Mutter.DisplayConfig"
MUTTER_PATH = "/org/gnome/Mutter/DisplayConfig"


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def read_int(name):
    with open(os.path.join(SYSFS, name)) as f:
        return int(f.read().strip())


class Sync:
    def __init__(self):
        self.session = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.target_max = read_int("max_brightness")
        self.last_written = None
        self.sub = None

    # --- mutter side -----------------------------------------------------

    def mutter_backlight(self):
        res = self.session.call_sync(
            MUTTER, MUTTER_PATH, "org.freedesktop.DBus.Properties", "Get",
            GLib.Variant("(ss)", (MUTTER, "Backlight")),
            GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, -1, None)
        serial, monitors = res.unpack()[0]
        return serial, monitors

    def panel_entry(self, monitors):
        for m in monitors:
            if m.get("connector") == PANEL:
                return m
        return None

    def on_mutter_appeared(self, *_):
        log("mutter appeared")
        if self.sub is None:
            self.sub = self.session.signal_subscribe(
                MUTTER, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                MUTTER_PATH, None, Gio.DBusSignalFlags.NONE,
                self.on_props_changed)
        try:
            self.push_current_to_slider()
        except GLib.Error as e:
            log(f"initial sync failed: {e.message}")

    def on_mutter_vanished(self, *_):
        log("mutter vanished")
        if self.sub is not None:
            self.session.signal_unsubscribe(self.sub)
            self.sub = None
        self.last_written = None

    def push_current_to_slider(self):
        """Set the slider to the panel's real brightness, once at start."""
        serial, monitors = self.mutter_backlight()
        m = self.panel_entry(monitors)
        if m is None:
            log(f"{PANEL} not in mutter Backlight list")
            return
        lo, hi = m["min"], m["max"]
        cur = read_int("brightness")
        value = max(lo, min(hi, round(cur * hi / self.target_max)))
        # Remember what the panel already has so the echo of this change
        # doesn't round it to a slightly different raw value.
        self.last_written = (value, cur)
        self.session.call_sync(
            MUTTER, MUTTER_PATH, MUTTER, "SetBacklight",
            GLib.Variant("(usi)", (serial, PANEL, value)),
            None, Gio.DBusCallFlags.NONE, -1, None)
        log(f"slider set to {value}/{hi} (panel {cur}/{self.target_max})")

    def on_props_changed(self, _conn, _sender, _path, _iface, _sig, params):
        iface, changed, _invalid = params.unpack()
        if iface != MUTTER or "Backlight" not in changed:
            return
        _serial, monitors = changed["Backlight"]
        m = self.panel_entry(monitors)
        if m is None or not m.get("active", True):
            return
        self.apply(m["value"], m["min"], m["max"])

    # --- panel side ------------------------------------------------------

    def apply(self, value, lo, hi):
        if self.last_written and self.last_written[0] == value:
            return
        raw = round(value * self.target_max / hi)
        raw = max(1, min(self.target_max, raw))
        try:
            self.system.call_sync(
                "org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                "org.freedesktop.login1.Session", "SetBrightness",
                GLib.Variant("(ssu)", ("backlight", TARGET, raw)),
                None, Gio.DBusCallFlags.NONE, -1, None)
            self.last_written = (value, raw)
        except GLib.Error as e:
            log(f"SetBrightness failed: {e.message}")


def main():
    if not os.path.isdir(SYSFS):
        log(f"{SYSFS} not found; nothing to do")
        return 0
    s = Sync()
    Gio.bus_watch_name_on_connection(
        s.session, MUTTER, Gio.BusNameWatcherFlags.NONE,
        s.on_mutter_appeared, s.on_mutter_vanished)
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
