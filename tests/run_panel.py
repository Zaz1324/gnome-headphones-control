#!/usr/bin/env python3
"""Shows the tray icon in a real panel on a virtual screen, with a pretend BlueZ.

    python3 tests/run_panel.py xfce|plasma PICTURE_FOLDER

Needs Xvfb, xdotool, ImageMagick and the panel. Meant for the automatic tests:
it has its own bus and home folder, but starts a whole desktop panel.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

from gi.repository import Gio, GLib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OURS, PATH = "io.github.zaz1324.HeadphonesControl", "/io/github/zaz1324/HeadphonesControl"
WATCHER = "org.kde.StatusNotifierWatcher"
XFCE_PANEL = """<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-panel" version="1.0">
  <property name="configver" type="int" value="2"/>
  <property name="panels" type="array"><value type="int" value="1"/>
    <property name="panel-1" type="empty">
      <property name="position" type="string" value="p=6;x=0;y=0"/>
      <property name="length" type="uint" value="100"/><property name="size" type="uint" value="32"/>
      <property name="position-locked" type="bool" value="true"/>
      <property name="plugin-ids" type="array"><value type="int" value="1"/></property>
    </property>
  </property>
  <property name="plugins" type="empty"><property name="plugin-1" type="string" value="systray">
    <property name="square-icons" type="bool" value="true"/></property></property>
</channel>"""


def main(panel, pictures):
    pictures = pathlib.Path(pictures).resolve()
    pictures.mkdir(exist_ok=True)
    folder = pathlib.Path(tempfile.mkdtemp())
    processes = []

    def start(name, command, environment, wait=False):
        log = open(pictures / f"{name}.log", "w")
        process = subprocess.Popen(list(map(str, command)), env=environment, text=True, stderr=log,
                                   stdout=subprocess.PIPE if wait else log)
        processes.append(process)
        return process.stdout.readline().strip() if wait else None

    try:
        home, runtime = folder / "home", folder / "run"
        runtime.mkdir(mode=0o700)
        xfce = home / ".config/xfce4/xfconf/xfce-perchannel-xml"
        xfce.mkdir(parents=True)
        (xfce / "xfce4-panel.xml").write_text(XFCE_PANEL)
        environment = {**{k: v for k, v in os.environ.items() if k in ("PATH", "USER")}, "HOME": str(home),
                       "XDG_RUNTIME_DIR": str(runtime), "DISPLAY": ":97", "LC_ALL": "C.UTF-8", "LIBGL_ALWAYS_SOFTWARE": "1",
                       "QT_QUICK_BACKEND": "software", "XDG_SESSION_TYPE": "x11", "XDG_STATE_HOME": str(folder / "state"),
                       "XDG_CURRENT_DESKTOP": {"xfce": "XFCE", "plasma": "KDE"}[panel], "KDE_FULL_SESSION": "true",
                       "KDE_SESSION_VERSION": "6"}
        start("xvfb", ["Xvfb", ":97", "-screen", "0", "1100x700x24"], environment)
        time.sleep(1)
        # The bus starts services by itself, so it needs to know the screen as well.
        address = start("bus", ["dbus-daemon", "--session", "--nofork", "--print-address"], environment, True)
        environment |= {"DBUS_SESSION_BUS_ADDRESS": address, "DBUS_SYSTEM_BUS_ADDRESS": address}
        start("bluez", [sys.executable, ROOT / "tests/fake_desktop.py", "--no-notifications"], environment, True)
        app = folder / "app"
        shutil.copytree(ROOT / "desktop", app)
        (app / "helper").mkdir()
        shutil.copy(ROOT / "tests/fake_helper.py", app / "helper/budsd.py")
        if panel == "xfce":
            start("panel", ["xfce4-panel"], environment)
        else:
            start("kwin", ["kwin_x11"], environment)
            start("kded", ["kded6"], environment)
            start("panel", ["plasmashell", "--no-respawn"], environment)
        start("tray", [sys.executable, app / "headphonectl", "tray"], environment)
        bus = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)

        def call(name, path, interface, method, arguments=None):
            return bus.call_sync(name, path, interface, method, arguments, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()

        def get(name, path, interface, key):
            return call(name, path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (interface, key)))[0]

        def wait(what, check, seconds=45):
            end, error = time.monotonic() + seconds, None
            while time.monotonic() < end:
                try:
                    if check():
                        print("ok  ", what, flush=True)
                        return
                except (GLib.Error, TypeError) as caught:       # TypeError: no state yet
                    error = caught
                time.sleep(0.3)
            raise SystemExit(f"FAIL {what}: {error}")

        def picture(name):
            subprocess.run(["import", "-window", "root", pictures / f"{panel}-{name}.png"], env=environment, check=True)

        wait("the panel accepts the icon", lambda: any(
            "StatusNotifierItem" in item for item in get(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisteredStatusNotifierItems")))
        call(OURS, PATH, OURS, "Connect")
        wait("battery arrives", lambda: json.loads(get(OURS, PATH, OURS, "State"))["battery"]["left"]["level"] == 85)
        time.sleep(6 if panel == "plasma" else 2)
        picture("icon")
        # Accepting an icon is not showing it: look at the panel itself.
        area = {"xfce": "200x30+0+0", "plasma": "500x44+600+656"}[panel]
        def colours(name):
            return int(subprocess.run(["convert", pictures / f"{panel}-{name}.png", "-crop", area, "+repage", "-format",
                                       "%k", "info:"], capture_output=True, text=True, check=True).stdout)
        print("     colours in the panel:", colours("icon"))
        if colours("icon") < 8:
            raise SystemExit("FAIL the icon is not visible in the panel")
        for number, (x, y) in enumerate({"xfce": [(16, 16)], "plasma": [(900, 678), (860, 678), (940, 678)]}[panel]):
            subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "3"], env=environment, check=True)
            time.sleep(2)
            picture(f"menu{number}")
            subprocess.run(["xdotool", "key", "Escape"], env=environment, check=True)
    finally:
        for process in reversed(processes):
            process.kill()
            process.wait()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
