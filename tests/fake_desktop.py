"""A private D-Bus with a pretend BlueZ, tray panel and notification service.

    python3 tests/fake_desktop.py       runs it on the bus given by DBUS_SYSTEM_BUS_ADDRESS

Everything around the headphones can be tried this way without Bluetooth.
"""
import json
import os
import pathlib
import sys

from gi.repository import Gio, GLib

DEVICE_XML = """<node><interface name="org.bluez.Device1">
  <method name="Connect"/><method name="Disconnect"/>
  <property name="Address" type="s" access="read"/><property name="Alias" type="s" access="read"/>
  <property name="Icon" type="s" access="read"/><property name="Paired" type="b" access="read"/>
  <property name="Connected" type="b" access="read"/><property name="UUIDs" type="as" access="read"/>
</interface><interface name="org.bluez.Battery1"><property name="Percentage" type="y" access="read"/></interface></node>"""
MANAGER_XML = """<node><interface name="org.freedesktop.DBus.ObjectManager">
  <method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>
  <signal name="InterfacesAdded"><arg type="o"/><arg type="a{sa{sv}}"/></signal>
  <signal name="InterfacesRemoved"><arg type="o"/><arg type="as"/></signal>
</interface></node>"""
WATCHER_XML = """<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="Registered"><arg type="as" direction="out"/></method>
</interface></node>"""
NOTIFY_XML = """<node><interface name="org.freedesktop.Notifications">
  <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
    <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
    <arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
  <method name="Shown"><arg type="as" direction="out"/></method>
</interface></node>"""
LOCALE_XML = """<node><interface name="org.freedesktop.locale1">
  <property name="Locale" type="as" access="read"/><property name="VConsoleKeymap" type="s" access="read"/>
  <property name="X11Layout" type="s" access="read"/><property name="X11Variant" type="s" access="read"/>
  <property name="X11Model" type="s" access="read"/><property name="X11Options" type="s" access="read"/>
</interface></node>"""

TRANSPORT = "org.bluez.MediaTransport1"
STALL_MS, DROP_MS = 2000, 1500

DEVICES = [("AA:BB:CC:00:00:01", "Redmi Buds 6 Lite", "audio-headset", 80),
           ("AA:BB:CC:00:00:02", "WH-1000XM4", "audio-headphones", None),
           ("AA:BB:CC:00:00:03", "Some Keyboard", "input-keyboard", 50)]


class Desktop:
    def __init__(self, panel=True, notifications=True):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.devices, self.registered, self.shown, self.failures = {}, [], [], 0
        self.stalls, self.music, self.audio = 0, True, set()
        for address, name, icon, level in DEVICES:
            path = "/org/bluez/hci0/dev_" + address.replace(":", "_")
            self.devices[path] = {"Address": GLib.Variant("s", address), "Alias": GLib.Variant("s", name),
                                  "Icon": GLib.Variant("s", icon), "Paired": GLib.Variant("b", True),
                                  "Connected": GLib.Variant("b", False), "UUIDs": GLib.Variant("as", []),
                                  "Percentage": GLib.Variant("y", level or 0), "level": level}
            for interface in Gio.DBusNodeInfo.new_for_xml(DEVICE_XML).interfaces:
                if level is not None or not interface.name.endswith("Battery1"):
                    self.bus.register_object(path, interface, self.device_call, self.device_get, None)
        self.export("/", MANAGER_XML, lambda *_: (
            {p: self.interfaces(p) for p in self.devices} | {self.channel(p): {TRANSPORT: {}} for p in self.audio},))
        self.own("org.bluez")
        if notifications:
            self.export("/org/freedesktop/Notifications", NOTIFY_XML, self.notify)
            self.own("org.freedesktop.Notifications")
        if panel:
            self.export("/StatusNotifierWatcher", WATCHER_XML, self.watcher)
            self.own("org.kde.StatusNotifierWatcher")

    def add_locale(self):
        """GNOME Shell 47 crashes without the system's keyboard layout service."""
        values = {"Locale": GLib.Variant("as", ["LANG=C.UTF-8"]), "X11Layout": GLib.Variant("s", "us")}
        self.bus.register_object("/org/freedesktop/locale1", Gio.DBusNodeInfo.new_for_xml(LOCALE_XML).interfaces[0], None,
                                 lambda _b, _s, _p, _i, name: values.get(name, GLib.Variant("s", "")), None)
        self.own("org.freedesktop.locale1")

    def own(self, name):
        self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                           GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, -1, None)

    def export(self, path, xml, handler):
        interface = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]

        def call(_bus, _sender, _path, _interface, method, arguments, invocation):
            types = "".join(a.signature for a in interface.lookup_method(method).out_args)
            result = handler(method, arguments.unpack())
            invocation.return_value(GLib.Variant(f"({types})", result) if types else None)
        self.bus.register_object(path, interface, call, None, None)

    def interfaces(self, path):
        device = self.devices[path]
        found = {"org.bluez.Device1": {k: v for k, v in device.items() if k not in ("Percentage", "level")}}
        if device["level"] is not None:
            found["org.bluez.Battery1"] = {"Percentage": device["Percentage"]}
        return found

    def device_get(self, _bus, _sender, path, _interface, name):
        return self.devices[path][name]

    def device_call(self, _bus, _sender, path, _interface, method, _arguments, invocation):
        if method == "Connect" and self.failures:
            self.failures -= 1
            invocation.return_dbus_error("org.bluez.Error.Failed", "br-connection-page-timeout")
            return
        if method == "Connect" and self.devices[path]["Connected"].unpack() and path not in self.audio:
            invocation.return_dbus_error("org.bluez.Error.Failed", "br-connection-busy")
            return
        if method == "Connect" and self.stalls:
            self.stalls -= 1
            self.link(path, True)
            GLib.timeout_add(STALL_MS, self.stalled, path, invocation)
            return
        if method == "Disconnect":
            self.sound(path, False)
        self.link(path, method == "Connect")
        if method == "Connect" and self.music:
            self.sound(path, True)
        invocation.return_value(None)

    def link(self, path, up):
        self.devices[path]["Connected"] = GLib.Variant("b", up)
        self.bus.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged", GLib.Variant(
            "(sa{sv}as)", ("org.bluez.Device1", {"Connected": self.devices[path]["Connected"]}, [])))

    @staticmethod
    def channel(path):
        return path + "/sep1/fd0"

    def sound(self, path, on):
        if on == (path in self.audio):
            return
        (self.audio.add if on else self.audio.discard)(path)
        name, signature, value = ("InterfacesAdded", "(oa{sa{sv}})", {TRANSPORT: {}}) if on else \
            ("InterfacesRemoved", "(oas)", [TRANSPORT])
        self.bus.emit_signal(None, "/", "org.freedesktop.DBus.ObjectManager", name,
                             GLib.Variant(signature, (self.channel(path), value)))

    def stalled(self, path, invocation):
        """BlueZ gives up on the audio channel. It drops the link a little later, unless a program still uses it."""
        invocation.return_dbus_error("org.bluez.Error.Failed", "br-connection-create-socket")

        def drop():
            if not self.link_in_use():
                self.link(path, False)
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(DROP_MS, drop)
        return GLib.SOURCE_REMOVE

    @staticmethod
    def link_in_use():
        """fake_helper.py leaves its process number here."""
        try:
            return pathlib.Path("/proc", pathlib.Path(os.environ["FAKE_LINK"]).read_text()).exists()
        except (KeyError, OSError):
            return False

    def watcher(self, method, arguments):
        if method == "RegisterStatusNotifierItem":
            self.registered.append(arguments[0])
            return None
        return (self.registered,)

    def notify(self, method, arguments):
        if method == "Notify":
            self.shown.append(arguments[3])
            return (len(self.shown),)
        return (self.shown,)


if __name__ == "__main__":
    in_shell = "--no-notifications" in sys.argv         # GNOME Shell brings its own
    desktop = Desktop(panel=not in_shell, notifications=not in_shell)
    if in_shell:
        desktop.add_locale()
    if "--fail-once" in sys.argv:
        desktop.failures = 1
    if "--stall-once" in sys.argv:
        desktop.stalls = 1
    desktop.music = "--no-music" not in sys.argv
    print("ready", flush=True)
    GLib.MainLoop().run()
