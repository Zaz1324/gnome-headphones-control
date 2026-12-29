#!/usr/bin/env python3
"""Runs the extension in a real GNOME Shell on a virtual screen, with a pretend BlueZ.

    python3 tests/run_shell.py [SCREENSHOT.png]

Nothing of your own session is touched: it has its own buses, settings and home folder.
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
UUID = json.loads((ROOT / "extension/metadata.json").read_text())["uuid"]
SHELL = "org.gnome.Shell"
BUDS = ("/org/gnome/Shell/Extensions/RedmiBuds", "org.gnome.Shell.Extensions.RedmiBuds")


class Run:
    def __init__(self, folder):
        self.folder, self.processes = folder, []
        home = folder / "home"
        config = home / ".config/glib-2.0/settings"
        config.mkdir(parents=True)
        (config / "keyfile").write_text(
            f"[org/gnome/shell]\nenabled-extensions=['{UUID}']\nwelcome-dialog-last-shown-version='999'\n"
            "disable-user-extensions=false\n")
        runtime = folder / "run"
        runtime.mkdir(mode=0o700)
        self.environment = {
            **{k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "USER", "LOGNAME")},
            "HOME": str(home), "XDG_RUNTIME_DIR": str(runtime), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state"),
            "GSETTINGS_BACKEND": "keyfile", "WAYLAND_DISPLAY": "wayland-test", "GDK_BACKEND": "wayland",
            "XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland", "LC_ALL": "C.UTF-8",
            "LIBGL_ALWAYS_SOFTWARE": "1", "NO_AT_BRIDGE": "1", "FAKE_LINK": str(folder / "link")}
        # The settings window is started by the bus, so the bus must only know the virtual screen.
        address = self.start("bus", ["dbus-daemon", "--session", "--nofork", "--print-address"], self.environment, True)
        self.environment |= {"DBUS_SESSION_BUS_ADDRESS": address, "DBUS_SYSTEM_BUS_ADDRESS": address}
        self.bus = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.start("bluez", [sys.executable, ROOT / "tests/fake_desktop.py", "--no-notifications", "--stall-once"],
                   self.environment, True)
        subprocess.run([ROOT / "install.sh"], env=self.environment, check=True, stdout=subprocess.DEVNULL)
        shutil.copy(ROOT / "tests/fake_helper.py",
                    home / f".local/share/gnome-shell/extensions/{UUID}/helper/budsd.py")
        self.start("shell", ["gnome-shell", "--headless", "--unsafe-mode", "--wayland-display", "wayland-test",
                             "--virtual-monitor", "1280x800"],
                   self.environment)

    def start(self, name, command, environment, wait=False):
        log = open(self.folder / f"{name}.log", "w")
        process = subprocess.Popen(list(map(str, command)), env=environment, stderr=log, text=True,
                                   stdout=subprocess.PIPE if wait else log)
        self.processes.append(process)
        return process.stdout.readline().strip() if wait else None

    def call(self, name, path, interface, method, signature="()", arguments=()):
        return self.bus.call_sync(name, path, interface, method, GLib.Variant(signature, arguments), None,
                                  Gio.DBusCallFlags.NO_AUTO_START, 10000, None).unpack()

    def evaluate(self, code):
        good, text = self.call(SHELL, "/org/gnome/Shell", SHELL, "Eval", "(s)", (code,))
        if not good:
            raise RuntimeError(f"{code}: {text}")
        return json.loads(text) if text else None

    def wait(self, what, check, seconds=30):
        end, error = time.monotonic() + seconds, None
        while time.monotonic() < end:
            try:
                found = check()
                if found:
                    print("ok  ", what, flush=True)
                    return found
            except (GLib.Error, RuntimeError, ValueError, TypeError) as caught:
                error = caught
            time.sleep(0.25)
        raise SystemExit(f"FAIL {what}: {error}\n{self.log()}")

    def log(self):
        lines = (self.folder / "shell.log").read_text(errors="replace").splitlines()
        bus = (self.folder / "bus.log").read_text(errors="replace").splitlines()
        return "\n".join(lines[-60:] + ["-- bus --"] + bus[-15:])

    def state(self):
        return json.loads(self.call(SHELL, BUDS[0], "org.freedesktop.DBus.Properties", "Get", "(ss)",
                                    (BUDS[1], "State"))[0])

    def picture(self, name):
        self.evaluate("Main.messageTray._bannerBin.hide(); 1")       # "Screen Lock disabled"
        path = pathlib.Path(name).resolve()
        self.call(SHELL, "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot", "(bbs)",
                  (False, False, str(path)))
        # Newer image libraries need a sandbox that containers do not allow; the file is empty then.
        if path.stat().st_size:
            print("     picture:", name)
        else:
            path.unlink()

    def stop(self):
        for process in reversed(self.processes):
            process.kill()
            process.wait()


def check(run, picture):
    version = run.wait("GNOME Shell starts", lambda: run.call(
        SHELL, "/org/gnome/Shell", "org.freedesktop.DBus.Properties", "Get", "(ss)", (SHELL, "ShellVersion"))[0], 150)
    print("     GNOME Shell", version)

    def info():
        found = run.call(SHELL, "/org/gnome/Shell", "org.gnome.Shell.Extensions", "GetExtensionInfo", "(s)", (UUID,))[0]
        if found.get("error"):
            raise SystemExit(f"FAIL extension error: {found['error']}\n{run.log()}")
        return found.get("state") == 1
    run.wait("extension is enabled", info)
    run.evaluate("Main.overview.hide(); 1")
    run.evaluate(f"""
        const extension = Main.extensionManager.lookup('{UUID}').stateObj;
        global._headphones = extension._indicator.toggle; 1""")
    run.wait("toggle is visible", lambda: run.evaluate("global._headphones.visible"))
    run.evaluate("global._headphones.emit('clicked', 0); 1")
    run.wait("click connects in spite of a stall and the battery arrives", lambda: run.state()["battery"]["left"]["level"] == 85)
    objects = run.call("org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")[0]
    if not any("org.bluez.MediaTransport1" in interfaces for interfaces in objects.values()):
        raise SystemExit("FAIL the battery is shown but there is no sound: the link was held during the stall")
    print("ok   with sound")
    run.wait("subtitle shows both earbuds", lambda: run.evaluate("global._headphones.subtitle") == "Left 85 · Right 72")
    run.evaluate("Main.panel.statusArea.quickSettings.menu.open(); 1")
    time.sleep(1)
    run.evaluate("global._headphones.menu.open(); 1")
    run.wait("menu opens", lambda: run.evaluate("global._headphones.menu.isOpen"))
    run.wait("three noise buttons, none for a missing mode", lambda: run.evaluate(
        "Object.values(global._headphones._modes).map(b => b.visible).join()") == "true,false,true,true")
    run.wait("levels are stacked, not side by side", lambda: run.evaluate(
        "(b => { const [a, c] = b.get_children(); return c.allocation.y1 >= a.allocation.y2; })"
        "(global._headphones._parts.left.box)"))
    run.evaluate("global._headphones._modes.anc.emit('clicked', 0); 1")
    run.wait("noise cancelling turns on", lambda: run.state()["mode"] == "anc"
             and run.evaluate("global._headphones._modes.anc.checked"))
    time.sleep(1)
    if picture:
        run.picture(picture)
    run.evaluate("Main.panel.closeQuickSettings(); 1")
    run.evaluate(f"Main.extensionManager.lookup('{UUID}').stateObj._cycleMode(); 1")
    run.wait("shortcut goes to the next mode and shows it", lambda: run.state()["mode"] == "off" and run.evaluate(
        "Main.osdWindowManager._osdWindows.some(w => w.visible && w._label.text === 'Noise control off')"))
    out = subprocess.run([sys.executable, ROOT / "desktop/headphonectl", "mode", "transparency"], env=run.environment,
                         capture_output=True, text=True, timeout=30)
    if out.stdout != "transparency\n":
        raise SystemExit(f"FAIL headphonectl with the extension: {out.stdout}{out.stderr}")
    print("ok   headphonectl works through the extension")
    out = subprocess.run([sys.executable, ROOT / "desktop/headphonectl", "tray"], env=run.environment,
                         capture_output=True, text=True, timeout=30)
    if "not needed" not in out.stdout:
        raise SystemExit(f"FAIL the tray icon should stay away: {out.stdout}{out.stderr}")
    print("ok   the tray icon stays away while the extension runs")
    run.evaluate(f"Main.extensionManager.lookup('{UUID}').stateObj.openPreferences(); 1")
    run.wait("settings window opens", lambda: run.evaluate(
        "global.get_window_actors().some(a => a.meta_window.title === 'Headphones Control')"))
    time.sleep(1)
    broken = [line for line in (run.folder / "bus.log").read_text(errors="replace").splitlines()
              if "JS ERROR" in line or "TypeError" in line or "ReferenceError" in line]
    if broken or not run.evaluate("global.get_window_actors().some(a => a.meta_window.title === 'Headphones Control')"):
        raise SystemExit("FAIL settings window:\n" + (run.folder / "bus.log").read_text(errors="replace")[-3000:])
    if picture:
        run.picture(str(picture).replace(".png", "-settings.png"))
    for enabled in (False, True, False):
        run.evaluate(f"Main.extensionManager.{'enable' if enabled else 'disable'}Extension('{UUID}'); 1")
        wanted = 1 if enabled else 2
        run.wait(f"extension turns {'on' if enabled else 'off'} again", lambda wanted=wanted: run.call(
            SHELL, "/org/gnome/Shell", "org.gnome.Shell.Extensions", "GetExtensionInfo", "(s)",
            (UUID,))[0].get("state") == wanted)
    problems = [line for line in run.log().splitlines() if UUID in line and "rror" in line]
    if problems:
        raise SystemExit("FAIL errors in the log:\n" + "\n".join(problems))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        shell = Run(pathlib.Path(directory))
        try:
            check(shell, sys.argv[1] if len(sys.argv) > 1 else None)
        finally:
            shell.stop()
