# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tray icon for every desktop, spoken directly over D-Bus.

StatusNotifierItem and com.canonical.dbusmenu are what KDE Plasma, Cinnamon, XFCE,
MATE, LXQt, Budgie, Waybar and Ubuntu's GNOME understand. Doing it without a
toolkit keeps the program small and free of GTK or Qt.
"""
import json
import os
import pathlib
import signal

from gi.repository import Gio, GLib

from device import PARTS, Headphones, value
from texts import _

BUS_NAME = "io.github.zaz1324.HeadphonesControl"
PATH = "/io/github/zaz1324/HeadphonesControl"
SHELL = ("org.gnome.Shell", "/org/gnome/Shell/Extensions/RedmiBuds", "org.gnome.Shell.Extensions.RedmiBuds")
WATCHER = "org.kde.StatusNotifierWatcher"
ICON = "headphones-control-symbolic"
LOW = 20
PART_NAMES = {"left": _("Left"), "right": _("Right"), "case": _("Case"), "single": _("Battery")}
MODE_NAMES = {"anc": _("Noise cancelling"), "adaptive": _("Adaptive mode"),
              "off": _("Noise control off"), "transparency": _("Transparency mode")}

CONTROL_XML = f"""<node><interface name="{BUS_NAME}">
  <method name="Send"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="NextMode"><arg type="b" direction="out"/></method>
  <method name="Connect"/><method name="Disconnect"/>
  <property name="State" type="s" access="read"/>
</interface></node>"""

ITEM_XML = """<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/><property name="IconThemePath" type="s" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/><property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/><property name="XAyatanaLabel" type="s" access="read"/>
  <property name="XAyatanaLabelGuide" type="s" access="read"/>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="XAyatanaSecondaryActivate"><arg type="u" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
  <signal name="NewIcon"/><signal name="NewToolTip"/><signal name="NewTitle"/>
  <signal name="NewStatus"><arg type="s"/></signal>
  <signal name="XAyatanaNewLabel"><arg type="s"/><arg type="s"/></signal>
</interface></node>"""

MENU_XML = """<node><interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
  <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
    <arg type="a(ia{sv})" direction="out"/></method>
  <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/>
    <arg type="v" direction="out"/></method>
  <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/>
    <arg type="u" direction="in"/></method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
    <arg type="ai" direction="out"/></method>
  <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>"""


def percent(level):
    return _("{n}%").replace("{n}", str(level))


def label(text):
    return {"label": GLib.Variant("s", text.replace("_", "__"))}      # a single _ would mark an access key


def lowest(device):
    """The level that matters: the emptier earbud, not the case."""
    levels = [b["level"] for part in ("left", "right", "single") if (b := (device.state or {}).get("battery", {}).get(part))]
    return min(levels) if levels else None


def level_lines(device):
    lines = []
    for part in PARTS:
        reading = device.level(part)
        if not reading or (part == "single" and any(device.level(p) for p in PARTS[:3])):
            continue
        text = f"{PART_NAMES[part]}: {percent(reading['level'])}"
        if reading["charging"]:
            text += f" ({_('charging')})"
        elif not reading["live"]:
            text += f" ({_('last seen')})"
        lines.append(text)
    return lines


def status_line(device):
    if device.connecting or (device.waiting_for_audio and not device.failed):
        return _("Connecting…")
    if device.failed:
        return _("Could not connect")
    return _("Connected") if device.connected else _("Not connected")


class Tray:
    def __init__(self, loop):
        self.loop = loop
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.revision, self.actions, self.items = 1, {}, []
        self.shown, self.warned, self.notification = None, False, 0
        self.item_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.device = None
        self.device = Headphones(self.sync)
        self._export(PATH, CONTROL_XML, self._control)
        self._export("/StatusNotifierItem", ITEM_XML, self._item_call)
        self._export("/MenuBar", MENU_XML, self._menu_call)
        self.sync()
        Gio.bus_own_name_on_connection(self.bus, self.item_name, Gio.BusNameOwnerFlags.NONE, None, None)
        # Panels come and go; register again with each new one.
        Gio.bus_watch_name_on_connection(self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self._register(), None)

    def _export(self, path, xml, handler):
        interface = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]

        def call(_bus, _sender, _path, _interface, method, arguments, invocation):
            signature = "".join(a.signature for a in interface.lookup_method(method).out_args)
            result = handler(method, arguments.unpack())
            invocation.return_value(GLib.Variant(f"({signature})", result) if signature else None)

        def get(_bus, _sender, _path, _interface, name):
            return (self.menu_properties() if path == "/MenuBar" else self.properties())[name]
        self.bus.register_object(path, interface, call, get, None)

    def _register(self):
        self.bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (self.item_name,)), None, Gio.DBusCallFlags.NONE, -1, None, None)

    def properties(self):
        device = self.device
        level = lowest(device)
        tip = "\n".join([status_line(device), *level_lines(device)])
        text = percent(level) if level is not None else ""
        return {
            "Category": GLib.Variant("s", "Hardware"), "Id": GLib.Variant("s", "headphones-control"),
            "Title": GLib.Variant("s", device.name or _("Headphones")),
            "Status": GLib.Variant("s", "Active" if device.proxy else "Passive"),
            "IconName": GLib.Variant("s", ICON),
            "IconThemePath": GLib.Variant("s", str(pathlib.Path(__file__).resolve().parent / "icons")),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (ICON, [], device.name or _("Headphones"), tip)),
            "ItemIsMenu": GLib.Variant("b", True), "Menu": GLib.Variant("o", "/MenuBar"),
            "XAyatanaLabel": GLib.Variant("s", text), "XAyatanaLabelGuide": GLib.Variant("s", "100%"),
            "State": GLib.Variant("s", json.dumps(device.snapshot())),
        }

    @staticmethod
    def menu_properties():
        return {"Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"), "IconThemePath": GLib.Variant("as", [])}

    # -- the menu -----------------------------------------------------------------
    def _build(self):
        """[(id, properties)]; ids stay the same for the same kind of row."""
        device, rows, actions = self.device, [], {}
        separator = {"type": GLib.Variant("s", "separator")}

        def add(number, properties, action=None):
            if action:
                actions[number] = action
            elif properties is not separator and not 10 <= number < 20:     # greyed out, the levels are hard to read
                properties["enabled"] = GLib.Variant("b", False)
            rows.append((number, properties))

        if device.proxy:
            add(1, label(f"{device.name}: {status_line(device)}"))
            for i, line in enumerate(level_lines(device)):
                add(10 + i, label(line))
            modes = (device.state or {}).get("modes", [])
            if modes:
                add(20, separator)
            for i, mode in enumerate(MODE_NAMES):
                if mode in modes:
                    row = label(MODE_NAMES[mode])
                    row["toggle-type"] = GLib.Variant("s", "radio")
                    row["toggle-state"] = GLib.Variant("i", int(device.state["mode"] == mode))
                    add(21 + i, row, lambda mode=mode: device.send({"mode": mode}))
            add(30, separator)
            if device.connected:
                add(31, label(_("Disconnect")), device.disconnect)
            elif not device.connecting:
                add(32, label(_("Connect")), device.connect)
            for i, other in enumerate(device.others()):
                add(40 + i, label(_("Connect to {name}").replace("{name}", value(other, "Alias") or "?")),
                    lambda other=other: device.connect(other))
        else:
            add(1, label(_("No paired headphones")))
        add(90, separator)
        add(91, label(_("Quit")), self.loop.quit)
        self.items, self.actions = rows, actions

    def _rows(self):
        """Properties by id; 0 is the menu itself."""
        return {0: {"children-display": GLib.Variant("s", "submenu")}, **dict(self.items)}

    def _menu_call(self, method, arguments):
        if method == "GetLayout":
            children = [GLib.Variant("(ia{sv}av)", (n, p, [])) for n, p in self.items] if arguments[0] == 0 else []
            return self.revision, (arguments[0], self._rows().get(arguments[0], {}), children)
        if method == "GetGroupProperties":
            wanted = arguments[0]
            return ([(n, p) for n, p in self._rows().items() if not wanted or n in wanted],)
        if method == "GetProperty":
            return (self._rows().get(arguments[0], {}).get(arguments[1], GLib.Variant("s", "")),)
        if method == "Event":
            self._event(*arguments[:2])
        if method == "EventGroup":
            for number, event, *_rest in arguments[0]:
                self._event(number, event)
            return ([],)
        if method == "AboutToShow":
            return (False,)
        if method == "AboutToShowGroup":
            return [], []
        return None

    def _event(self, number, event):
        if event == "clicked" and number in self.actions:
            self.actions[number]()

    def _item_call(self, method, _arguments):
        if method in ("SecondaryActivate", "XAyatanaSecondaryActivate"):      # middle click
            self.device.next_mode()

    def _control(self, method, arguments):
        if method == "Send":
            try:
                return (bool(self.device.send(json.loads(arguments[0]))),)
            except ValueError:
                return (False,)
        if method == "NextMode":
            return (self.device.next_mode(),)
        if method == "Connect":
            self.device.connect()
        if method == "Disconnect":
            self.device.disconnect()
        return None

    # -- telling the desktop --------------------------------------------------------
    def _emit(self, path, interface, name, value=None):
        self.bus.emit_signal(None, path, interface, name, value)

    def sync(self):
        if self.device is None:
            return                      # still starting
        self._build()
        shown = (str([(n, {k: v.print_(True) for k, v in p.items()}) for n, p in self.items]),
                 {k: v.print_(True) for k, v in self.properties().items()})
        if shown == self.shown:
            return
        self.shown = shown
        self.revision += 1
        item, now = "org.kde.StatusNotifierItem", self.properties()
        self._emit("/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated", GLib.Variant("(ui)", (self.revision, 0)))
        self._emit("/StatusNotifierItem", item, "NewToolTip")
        self._emit("/StatusNotifierItem", item, "NewTitle")
        self._emit("/StatusNotifierItem", item, "NewStatus", GLib.Variant("(s)", (now["Status"].unpack(),)))
        self._emit("/StatusNotifierItem", item, "XAyatanaNewLabel",
                   GLib.Variant("(ss)", (now["XAyatanaLabel"].unpack(), "100%")))
        self._emit(PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                   GLib.Variant("(sa{sv}as)", (BUS_NAME, {"State": now["State"]}, [])))
        self._warn_when_low()

    def _warn_when_low(self):
        level = lowest(self.device)
        if level is None or level > LOW:
            self.warned = self.warned and level is None
            return
        if self.warned:
            return
        self.warned = True
        text = "\n".join(level_lines(self.device))
        hints = {"desktop-entry": GLib.Variant("s", "headphones-control")}
        self.bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                      "Notify", GLib.Variant("(susssasa{sv}i)", (_("Headphones"), 0, "audio-headphones",
                      f"{self.device.name}: {_('Low battery')}", text, [], hints, -1)),
                      None, Gio.DBusCallFlags.NONE, -1, None, None)


def extension_active(bus):
    """The GNOME extension does all of this already, and only one program can talk to the headphones."""
    try:
        bus.call_sync(SHELL[0], SHELL[1], "org.freedesktop.DBus.Properties", "Get",
                      GLib.Variant("(ss)", (SHELL[2], "State")), None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return True
    except GLib.Error:
        return False


def run():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    if extension_active(bus):
        print("The GNOME extension is running, so the tray icon is not needed.")
        return 0
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                          GLib.Variant("(su)", (BUS_NAME, 4)), None, Gio.DBusCallFlags.NONE, -1, None)
    if reply.unpack()[0] != 1:
        print("Already running.")
        return 0
    loop = GLib.MainLoop()
    tray = Tray(loop)
    for number in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    # The extension announces its state as soon as somebody turns it on: leave the headphones to it.
    bus.signal_subscribe(SHELL[0], "org.freedesktop.DBus.Properties", "PropertiesChanged", SHELL[1], SHELL[2],
                         Gio.DBusSignalFlags.NONE, lambda *_: loop.quit())
    loop.run()
    tray.device.close()
    return 0
