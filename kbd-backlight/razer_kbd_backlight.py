#!/usr/bin/env python3
"""Expose the Razer keyboard backlight as a standard kbd_backlight LED.

The Blade's keyboard lighting is only reachable over hidraw, so the kernel
has no LED device for it and GNOME shows no keyboard-brightness slider.
This daemon uses the kernel's uleds module to create
/sys/class/leds/razer::kbd_backlight (0-100). UPower picks that up, GNOME
shows its keyboard slider (and the Fn brightness keys work), and every
change is forwarded to the keyboard with the Razer brightness command.

Runs as root (hidraw and /dev/uleds both need it).
"""

import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import razer_static  # noqa: E402  (installed next to this file)

from gi.repository import Gio, GLib  # noqa: E402

LED_NAME = "razer::kbd_backlight"
MAX = 100
STATE = "/var/lib/razer-kbd-backlight/brightness"


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Daemon:
    def __init__(self):
        self.kbd = None
        self.value = self.load()
        os.system("modprobe uleds")
        self.uleds = os.open("/dev/uleds", os.O_RDWR)
        # struct uleds_user_dev { char name[64]; int max_brightness; }
        os.write(self.uleds, struct.pack("64si", LED_NAME.encode(), MAX))
        self.sysfs = f"/sys/class/leds/{LED_NAME}/brightness"
        for _ in range(50):
            if os.path.exists(self.sysfs):
                break
            time.sleep(0.05)
        # Seed the LED with the saved value; this comes back to us via read().
        with open(self.sysfs, "w") as f:
            f.write(str(self.value))

    # --- persistence -----------------------------------------------------

    def load(self):
        try:
            with open(STATE) as f:
                return max(0, min(MAX, int(f.read().strip())))
        except (OSError, ValueError):
            return MAX

    def save(self):
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE, "w") as f:
                f.write(str(self.value))
        except OSError as e:
            log(f"save failed: {e}")

    # --- keyboard --------------------------------------------------------

    def open_kbd(self):
        if self.kbd is None:
            try:
                self.kbd = razer_static.find_device()
            except SystemExit as e:
                log(str(e))
        return self.kbd

    def push(self):
        for _ in range(2):
            fd = self.open_kbd()
            if fd is None:
                return False
            try:
                s = razer_static.send(fd, 0x0E, 0x04,
                                      [0x01, round(self.value * 255 / MAX)])
                if s[0] == 0x02:
                    return True
                log(f"brightness status 0x{s[0]:02x}")
            except OSError as e:
                log(f"keyboard write failed: {e}")
            # Device may have been re-enumerated (resume); reopen once.
            try:
                os.close(fd)
            except OSError:
                pass
            self.kbd = None
        return False

    # --- events ----------------------------------------------------------

    def on_led(self, fd, _cond):
        data = os.read(fd, 4)
        if len(data) == 4:
            self.value = struct.unpack("i", data)[0]
            self.push()
            self.save()
        return True

    def on_sleep(self, _c, _s, _p, _i, _sig, params):
        going_down = params.unpack()[0]
        if not going_down:
            # The resume hook resets the keyboard; re-apply our level after it.
            GLib.timeout_add_seconds(3, self.reapply)

    def reapply(self):
        self.kbd = None
        self.push()
        return False

    def run(self):
        GLib.io_add_watch(self.uleds, GLib.IO_IN, self.on_led)
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        bus.signal_subscribe(
            "org.freedesktop.login1", "org.freedesktop.login1.Manager",
            "PrepareForSleep", "/org/freedesktop/login1", None,
            Gio.DBusSignalFlags.NONE, self.on_sleep)
        log(f"{LED_NAME} ready at {self.value}/{MAX}")
        GLib.MainLoop().run()


if __name__ == "__main__":
    Daemon().run()
