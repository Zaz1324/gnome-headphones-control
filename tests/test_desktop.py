"""The tray icon and headphonectl, against a pretend BlueZ and panel on a private bus."""
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

try:
    from gi.repository import Gio, GLib
except ImportError:
    Gio = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
OURS = "io.github.zaz1324.HeadphonesControl"


@unittest.skipUnless(Gio and shutil.which("dbus-daemon"), "needs PyGObject and dbus-daemon")
class Desktop(unittest.TestCase):
    fake = ()

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.app = self.folder / "app"
        shutil.copytree(ROOT / "desktop", self.app, ignore=shutil.ignore_patterns("__pycache__"))
        (self.app / "helper").mkdir()
        shutil.copy(ROOT / "tests/fake_helper.py", self.app / "helper/budsd.py")
        daemon = self.start(["dbus-daemon", "--session", "--nofork", "--print-address"])
        address = daemon.stdout.readline().strip()
        self.environment = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": address, "DBUS_SESSION_BUS_ADDRESS": address,
                            "XDG_STATE_HOME": str(self.folder / "state"), "LC_ALL": "C.UTF-8", "LANGUAGE": "", "FAKE_LINK": str(self.folder / "link")}
        fake = self.start([sys.executable, ROOT / "tests/fake_desktop.py", *self.fake], env=self.environment)
        self.assertEqual(fake.stdout.readline().strip(), "ready")
        self.bus = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.addCleanup(self.bus.close_sync, None)

    def start(self, command, **options):
        process = subprocess.Popen(list(map(str, command)), stdout=subprocess.PIPE, text=True, **options)

        def stop():
            process.kill()
            process.wait()
            process.stdout.close()
        self.addCleanup(stop)
        return process

    def ctl(self, *arguments):
        return subprocess.run([sys.executable, self.app / "headphonectl", *arguments], env=self.environment,
                              capture_output=True, text=True, timeout=40)

    def call(self, name, path, interface, method, signature="()", arguments=()):
        return self.bus.call_sync(name, path, interface, method, GLib.Variant(signature, arguments), None,
                                  Gio.DBusCallFlags.NONE, 5000, None).unpack()

    def wait(self, check, message):
        for _ in range(100):
            try:
                found = check()
            except GLib.Error:
                found = None
            if found:
                return found
            time.sleep(0.1)
        self.fail(message)

    def tray(self):
        process = self.start([sys.executable, self.app / "headphonectl", "tray"], env=self.environment)
        self.item = self.wait(lambda: self.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                                                "org.kde.StatusNotifierWatcher", "Registered")[0], "no tray icon")[0]
        return process

    def property(self, name):
        return self.call(self.item, "/StatusNotifierItem", "org.freedesktop.DBus.Properties", "Get", "(ss)",
                         ("org.kde.StatusNotifierItem", name))[0]

    def menu(self):
        """{label: (id, properties)}"""
        _revision, (_id, _root, rows) = self.call(self.item, "/MenuBar", "com.canonical.dbusmenu", "GetLayout",
                                                  "(iias)", (0, -1, []))
        return {p["label"]: (n, p) for n, p, _ in rows if "label" in p}

    def click(self, text):
        self.call(self.item, "/MenuBar", "com.canonical.dbusmenu", "Event", "(isvu)",
                  (self.menu()[text][0], "clicked", GLib.Variant("i", 0), 0))

    # -- headphonectl on its own ------------------------------------------------------
    def test_commands_without_the_tray(self):
        result = self.ctl("status")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not connected", result.stderr)
        self.assertEqual(self.ctl("connect").stdout, "Redmi Buds 6 Lite connected\n")
        self.assertIn("already connected", self.ctl("connect").stdout)
        self.assertRegex(self.ctl().stdout, r"Redmi Buds 6 Lite\n  Left +85%\n  Right +72%\n  Case +40%  charging\n  Mode +off")
        state = json.loads(self.ctl("status", "--json").stdout)
        self.assertEqual((state["name"], state["battery"]["left"]["level"]), ("Redmi Buds 6 Lite", 85))
        self.assertEqual(self.ctl("mode", "anc").stdout, "anc\n")
        self.assertEqual(self.ctl("next").stdout, "transparency\n")
        wrong = self.ctl("mode", "adaptive")
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("anc, off, transparency", wrong.stderr)
        self.assertEqual(self.ctl("disconnect").stdout, "Redmi Buds 6 Lite disconnected\n")
        self.assertIn("unknown command", self.ctl("dance").stderr)

    # -- the tray -----------------------------------------------------------------------
    def test_tray_menu_from_connecting_to_quitting(self):
        process = self.tray()
        self.assertEqual((self.property("Status"), self.property("XAyatanaLabel")), ("Active", ""))
        self.assertNotIn("Some Keyboard", str(self.menu()))
        self.click("Connect")
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery in the menu")
        self.assertIn("Case: 40% (charging)", self.menu())
        self.assertNotIn("Adaptive mode", self.menu())
        self.assertEqual((self.property("Status"), self.property("XAyatanaLabel")), ("Active", "72%"))
        self.assertIn("Right: 72%", self.property("ToolTip")[3])
        self.assertTrue((pathlib.Path(self.property("IconThemePath")) / f"{self.property('IconName')}.svg").exists())
        self.click("Noise cancelling")
        self.wait(lambda: self.menu()["Noise cancelling"][1]["toggle-state"] == 1, "mode not shown")
        self.assertEqual(self.menu()["Noise control off"][1]["toggle-state"], 0)
        # Middle click goes to the next mode.
        self.call(self.item, "/StatusNotifierItem", "org.kde.StatusNotifierItem", "SecondaryActivate", "(ii)", (0, 0))
        self.wait(lambda: self.menu()["Noise control off"][1]["toggle-state"] == 1, "middle click did nothing")
        self.click("Connect to WH-1000XM4")
        self.wait(lambda: "Battery: 60%" in self.menu(), "did not follow the other headphones")
        self.assertNotIn("Noise cancelling", self.menu())
        self.click("Quit")
        self.assertEqual(process.wait(5), 0)

    def test_commands_share_the_connection_of_the_tray(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery")
        self.assertEqual(self.ctl("mode", "transparency").stdout, "transparency\n")
        self.assertEqual(self.menu()["Transparency mode"][1]["toggle-state"], 1)
        self.assertIn("Already running", self.ctl("tray").stdout)

    def test_low_battery_is_announced_once(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery")

        def set_left(level):
            self.call(OURS, "/io/github/zaz1324/HeadphonesControl", OURS, "Send", "(s)", (json.dumps({"test-left": level}),))
            self.wait(lambda: f"Left: {level}%" in self.menu(), "level not updated")
        for level in (20, 19, 18):
            set_left(level)
        shown = self.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                          "org.freedesktop.Notifications", "Shown")[0]
        self.assertEqual(shown, ["Redmi Buds 6 Lite: Low battery"])

    def test_a_crashed_helper_starts_again(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery")
        self.click("Noise cancelling")
        self.wait(lambda: self.menu()["Noise cancelling"][1]["toggle-state"] == 1, "mode not shown")
        self.call(OURS, "/io/github/zaz1324/HeadphonesControl", OURS, "Send", "(s)", ('{"crash": 1}',))
        self.wait(lambda: self.menu()["Noise control off"][1]["toggle-state"] == 1, "helper did not return")

    def test_tray_leaves_when_the_gnome_extension_starts(self):
        process = self.tray()
        self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                  "(su)", ("org.gnome.Shell", 4))
        self.bus.emit_signal(None, "/org/gnome/Shell/Extensions/RedmiBuds", "org.freedesktop.DBus.Properties",
                             "PropertiesChanged", GLib.Variant("(sa{sv}as)", (
                                 "org.gnome.Shell.Extensions.RedmiBuds", {"State": GLib.Variant("s", "null")}, [])))
        self.assertEqual(process.wait(5), 0)

    def test_every_menu_method_answers(self):
        self.tray()
        menu = ("com.canonical.dbusmenu",)
        self.assertEqual(self.call(self.item, "/MenuBar", *menu, "AboutToShow", "(i)", (0,)), (False,))
        self.assertEqual(self.call(self.item, "/MenuBar", *menu, "AboutToShowGroup", "(ai)", ([0],)), ([], []))
        self.assertTrue(self.call(self.item, "/MenuBar", *menu, "GetGroupProperties", "(aias)", ([], []))[0])
        self.assertEqual(self.call(self.item, "/MenuBar", *menu, "GetGroupProperties", "(aias)", ([0], [])),
                         ([(0, {"children-display": "submenu"})],))
        self.assertEqual(self.call(self.item, "/MenuBar", *menu, "GetProperty", "(is)", (91, "label")), ("Quit",))
        self.assertEqual(self.call(self.item, "/MenuBar", *menu, "EventGroup", "(a(isvu))",
                                   ([(1, "clicked", GLib.Variant("i", 0), 0)],)), ([],))
        self.assertIn("Version", self.call(self.item, "/MenuBar", "org.freedesktop.DBus.Properties", "GetAll", "(s)", menu)[0])

    # -- Waybar -------------------------------------------------------------------------
    def test_waybar_follows_the_headphones(self):
        process = self.start([sys.executable, self.app / "headphonectl", "waybar"], env=self.environment)
        self.assertEqual(json.loads(process.stdout.readline())["class"], "disconnected")
        self.ctl("connect")
        shown = json.loads(process.stdout.readline())
        self.assertEqual((shown["text"], shown["class"]), ("72%", "connected"))
        self.ctl("disconnect")
        self.assertEqual(json.loads(process.stdout.readline())["class"], "disconnected")
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(5), 0)


class RetryingConnection(Desktop):
    """The first attempt after resume often fails inside BlueZ."""
    fake = ("--fail-once",)

    def test_connect_tries_again(self):
        self.assertEqual(self.ctl("connect").stdout, "Redmi Buds 6 Lite connected\n")

    def test_tray_connect_tries_again(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Left: 85%" in self.menu(), "gave up after one attempt")


class StalledConnection(Desktop):
    """After boot or resume BlueZ can stop half way: linked, but no audio channel.

    It starts over by itself once the link is free, so nothing of ours may hold it.
    """
    fake = ("--stall-once",)

    def test_connect_waits_for_the_sound(self):
        self.assertEqual(self.ctl("connect").stdout, "Redmi Buds 6 Lite connected\n")
        self.assertIn("Left", self.ctl("status").stdout)

    def test_tray_connects_with_sound(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Redmi Buds 6 Lite: Connecting…" in self.menu() and "Disconnect" in self.menu(), "no link")
        self.assertNotIn("Left: 85%", self.menu())
        self.wait(lambda: "Left: 85%" in self.menu(), "the link was held without sound")
        self.assertIn("Redmi Buds 6 Lite: Connected", self.menu())

    def test_tray_leaves_the_link_alone_when_others_connect(self):
        self.tray()
        buds = ("org.bluez", "/org/bluez/hci0/dev_AA_BB_CC_00_00_01", "org.bluez.Device1", "Connect")
        with self.assertRaises(GLib.Error):
            self.call(*buds)
        self.wait(lambda: "Connect" in self.menu(), "the link was held without sound")
        self.call(*buds)
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery")

    def test_disconnect_ends_the_attempts(self):
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Disconnect" in self.menu(), "no link")
        self.click("Disconnect")
        self.wait(lambda: "Redmi Buds 6 Lite: Not connected" in self.menu(), "still trying")
        time.sleep(3)
        self.assertIn("Redmi Buds 6 Lite: Not connected", self.menu())


class WithoutMusic(Desktop):
    """Some headsets only carry calls and never open an audio channel."""
    fake = ("--no-music",)

    def test_battery_arrives_after_the_wait(self):
        file = self.app / "device.py"
        code = file.read_text()
        self.assertIn("AUDIO_WAIT_SECONDS = 30", code)
        file.write_text(code.replace("AUDIO_WAIT_SECONDS = 30", "AUDIO_WAIT_SECONDS = 2"))
        self.tray()
        self.click("Connect")
        self.wait(lambda: "Redmi Buds 6 Lite: Connecting…" in self.menu() and "Disconnect" in self.menu(), "no link")
        self.wait(lambda: "Left: 85%" in self.menu(), "no battery")
        self.assertIn("Redmi Buds 6 Lite: Connected", self.menu())


for name in [n for n in dir(Desktop) if n.startswith("test_")]:
    for case in (RetryingConnection, StalledConnection, WithoutMusic):
        setattr(case, name, None)                   # once is enough


if __name__ == "__main__":
    unittest.main()
