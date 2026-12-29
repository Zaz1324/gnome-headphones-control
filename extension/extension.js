// SPDX-License-Identifier: AGPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension, gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';

import {Headphones} from './device.js';

const N_ = text => text;     // marks text that is translated where it is shown
const PARTS = [['left', N_('Left')], ['right', N_('Right')], ['case', N_('Case')], ['single', N_('Battery')]];
const MODES = [['anc', N_('ANC')], ['adaptive', N_('Adaptive')], ['off', N_('Off')],
    ['transparency', N_('Ambient')]];
const MODE_NAMES = {
    anc: N_('Noise cancelling'), adaptive: N_('Adaptive mode'),
    off: N_('Noise control off'), transparency: N_('Transparency mode'),
};
const LOW = 20;
const CONFIRM_MS = 3000;     // how long a requested mode may take to be confirmed

const DBUS_PATH = '/org/gnome/Shell/Extensions/RedmiBuds';
const DBUS_XML = `<node><interface name="org.gnome.Shell.Extensions.RedmiBuds">
  <method name="Send"><arg type="s" direction="in" name="command"/><arg type="b" direction="out" name="sent"/></method>
  <property name="State" type="s" access="read"/>
</interface></node>`;

// GNOME 46 and 47 only know `vertical`, 51 only `orientation`.
const VERTICAL = 'orientation' in St.BoxLayout.prototype
    ? {orientation: Clutter.Orientation.VERTICAL} : {vertical: true};

// Before GNOME 49, show() took the monitor first, -1 for all of them.
function showOsd(icon, text) {
    const osd = Main.osdWindowManager;
    if (osd.showAll)
        osd.showAll(icon, text);
    else
        osd.show(-1, icon, text);
}

const percent = level => _('{n}%').replace('{n}', level);

function ago(time) {
    const minutes = Math.floor((Date.now() / 1000 - time) / 60);
    if (minutes < 1)
        return _('just now');
    if (minutes < 60)
        return _('{n} min ago').replace('{n}', minutes);
    if (minutes < 24 * 60)
        return _('{n} h ago').replace('{n}', Math.floor(minutes / 60));
    return _('{n} d ago').replace('{n}', Math.floor(minutes / 1440));
}

const LevelBar = GObject.registerClass(
class RedmiBudsLevelBar extends St.Widget {
    _init() {
        super._init({style_class: 'redmi-buds-bar', x_expand: true});
        this._fill = new St.Widget({style_class: 'redmi-buds-fill'});
        this.add_child(this._fill);
        this._level = 0;
    }

    setLevel(level) {
        this._level = level;
        this._fill.visible = level > 0;
        if (level <= LOW)
            this._fill.add_style_class_name('low');
        else
            this._fill.remove_style_class_name('low');
        this.queue_relayout();
    }

    vfunc_allocate(box) {
        this.set_allocation(box);
        const width = Math.round(box.get_width() * this._level / 100);
        const rtl = this.text_direction === Clutter.TextDirection.RTL;
        const x1 = rtl ? box.get_width() - width : 0;
        this._fill.allocate(new Clutter.ActorBox({x1, y1: 0, x2: x1 + width, y2: box.get_height()}));
    }
});

const HeadphonesToggle = GObject.registerClass(
class RedmiHeadphonesToggle extends QuickMenuToggle {
    _init(extension, device) {
        super._init({title: _('Headphones'), gicon: extension.icon('buds'), visible: false});
        this._device = device;
        this._extension = extension;
        this._headsetIcon = Gio.ThemedIcon.new('audio-headphones-symbolic');
        this.connect('clicked', () => device.toggleConnection().catch(logError));

        this._addLevels();
        this._addModes();
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._others = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._others);
        this.menu.addAction(_('Headphones settings'), () => {
            Main.panel.closeQuickSettings();
            extension.openPreferences();
        });
        this.menu.connect('open-state-changed', (_menu, open) => open && this.sync());
    }

    _addLevels() {
        const row = new St.BoxLayout({style_class: 'redmi-buds-parts', x_expand: true});
        row.layout_manager.homogeneous = true;
        this._parts = {};
        for (const [part, name] of PARTS) {
            const box = new St.BoxLayout({
                style_class: 'redmi-buds-part', x_expand: true,
                ...VERTICAL,
            });
            const level = new St.Label({style_class: 'redmi-buds-level'});
            const bar = new LevelBar();
            const note = new St.Label({style_class: 'redmi-buds-note'});
            box.add_child(new St.Label({style_class: 'redmi-buds-part-name', text: _(name)}));
            box.add_child(level);
            box.add_child(bar);
            box.add_child(note);
            row.add_child(box);
            this._parts[part] = {box, level, bar, note};
        }
        this._addRow(row);
    }

    _addModes() {
        const row = new St.BoxLayout({style_class: 'redmi-buds-modes', x_expand: true});
        row.layout_manager.homogeneous = true;
        this._modes = {};
        for (const [mode, name] of MODES) {
            const content = new St.BoxLayout({
                style_class: 'redmi-buds-mode-box',
                ...VERTICAL,
                x_align: Clutter.ActorAlign.CENTER,
            });
            content.add_child(new St.Icon({gicon: this._extension.icon(`mode-${mode}`), icon_size: 18}));
            content.add_child(new St.Label({
                style_class: 'redmi-buds-mode-label', text: _(name), x_align: Clutter.ActorAlign.CENTER,
            }));
            const button = new St.Button({
                style_class: 'button redmi-buds-mode', child: content,
                can_focus: true, x_expand: true, accessible_name: _(MODE_NAMES[mode]),
            });
            button.connect('clicked', () => this._device.send({mode}));
            row.add_child(button);
            this._modes[mode] = button;
        }
        this._modeRow = this._addRow(row);
    }

    _syncOthers() {
        const names = this._device.others.map(({name}) => name).join('\n');
        if (names === this._otherNames)
            return;
        this._otherNames = names;
        this._others.removeAll();
        for (const {name, connect} of this._device.others)
            this._others.addAction(_('Connect to {name}').replace('{name}', () => name), () => connect().catch(logError));
    }

    _addRow(actor) {
        const section = new PopupMenu.PopupMenuSection();
        section.actor.add_child(actor);
        this.menu.addMenuItem(section);
        return section.actor;
    }

    sync() {
        const device = this._device;
        this.visible = device.present;
        if (!device.present)
            return;

        const {connected} = device;
        this.title = device.name.replace(/^redmi /i, '');
        this.gicon = device.single ? this._headsetIcon : this._extension.icon('buds');
        this.checked = connected;
        this.subtitle = this._status();
        const mode = device.state?.mode;
        this.menu.setHeader(this.gicon, device.name, connected
            ? _(MODE_NAMES[mode] ?? N_('Connected'))
            : _('Not connected, last seen levels'));

        for (const [part, {box, level, bar, note}] of Object.entries(this._parts)) {
            box.visible = (part === 'single') === device.single;
            const value = device.level(part);
            level.text = value ? percent(value.level) : '–';
            bar.setLevel(value?.level ?? 0);
            if (!value)
                note.text = _('not seen yet');
            else if (!value.live)
                note.text = ago(value.time);
            else
                note.text = value.charging ? _('charging') : ' ';
            box[value?.live ? 'remove_style_class_name' : 'add_style_class_name']('redmi-buds-stale');
        }
        const modes = device.state?.modes ?? [];
        this._modeRow.visible = modes.length > 0;
        for (const [name, button] of Object.entries(this._modes)) {
            button.visible = modes.includes(name);
            button.checked = name === mode;
        }
        this._syncOthers();
    }

    _status() {
        const device = this._device;
        if (device.connecting)
            return _('Connecting…');
        if (device.failed)
            return _('Could not connect');
        if (device.waitingForAudio)
            return _('Connecting…');
        const {left, right, single} = device.state?.battery ?? {};
        if (single)
            return percent(single.level);
        if (left || right) {
            return [left && `${_('Left')} ${left.level}`, right && `${_('Right')} ${right.level}`]
                .filter(Boolean).join(' · ');
        }
        return device.connected ? _('Connected') : null;
    }
});

const HeadphonesIndicator = GObject.registerClass(
class RedmiHeadphonesIndicator extends SystemIndicator {
    _init(extension, device, settings) {
        super._init();
        this._device = device;
        this._settings = settings;
        this.add_style_class_name('power-status');
        this._icon = this._addIndicator();
        this._icon.gicon = extension.icon('buds');
        this._icon.visible = false;
        this._label = new St.Label({y_align: Clutter.ActorAlign.CENTER, visible: false});
        this.add_child(this._label);
        this.toggle = new HeadphonesToggle(extension, device);
        this.quickSettingsItems.push(this.toggle);
    }

    sync() {
        const {left, right, single} = this._device.state?.battery ?? {};
        const levels = [left, right, single].filter(Boolean).map(b => b.level);
        this._label.text = levels.length ? percent(Math.min(...levels)) : '';
        this._label.visible = levels.length > 0 && this._settings.get_boolean('show-percentage');
        this._icon.visible = this._device.connected;
        this.toggle.sync();
        this._icon.gicon = this.toggle.gicon;
    }

    destroy() {
        this.quickSettingsItems.forEach(item => item.destroy());
        this.quickSettingsItems = [];
        super.destroy();
    }
});

export default class RedmiBudsExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._device = new Headphones(this.dir.get_child('helper').get_child('budsd.py').get_path(), this._settings);
        this._indicator = new HeadphonesIndicator(this, this._device, this._settings);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);

        this._device.connect('changed', () => {
            this._indicator.sync();
            this._showPendingMode();
            this._dbus.emit_property_changed('State', new GLib.Variant('s', this.State));
        });
        this._device.connect('arrived', () => this._showArrival());
        this._settings.connectObject('changed::show-percentage', () => this._indicator.sync(), this);

        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_XML, this);
        this._dbus.export(Gio.DBus.session, DBUS_PATH);

        this._bind('shortcut-cycle', () => this._cycleMode());
        for (const [mode] of MODES)
            this._bind(`shortcut-${mode}`, () => this._requestMode(mode));
        this._bind('shortcut-connect', () => this._device.toggleConnection().catch(logError));
    }

    disable() {
        for (const name of this._bindings)
            Main.wm.removeKeybinding(name);
        this._bindings = null;
        this._dbus.unexport();
        this._dbus = null;
        this._settings.disconnectObject(this);
        this._device.destroy();
        this._device = null;
        this._indicator.destroy();
        this._indicator = null;
        this._settings = null;
        this._pendingMode = null;
    }

    icon(name) {
        return Gio.icon_new_for_string(`${this.path}/icons/${name}-symbolic.svg`);
    }

    _bind(name, action) {
        this._bindings ??= [];
        this._bindings.push(name);
        Main.wm.addKeybinding(name, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW, action);
    }

    _cycleMode() {
        const order = MODES.map(([mode]) => mode).filter(mode => this._device.state?.modes.includes(mode));
        const waiting = this._pendingMode && Date.now() - this._requestedAt < CONFIRM_MS;
        const current = waiting ? this._pendingMode : this._device.state?.mode;
        this._requestMode(order[(order.indexOf(current) + 1) % order.length]);
    }

    _requestMode(mode) {
        const {state, connected} = this._device;
        if (state?.modes.includes(mode) && this._device.send({mode})) {
            this._pendingMode = mode;
            this._requestedAt = Date.now();
        } else {
            showOsd(this._indicator.toggle.gicon,
                connected ? _('These headphones do not have this mode') : _('Headphones not connected'));
        }
        this._showPendingMode();
    }

    // Only shown once the buds confirm, so the on-screen label is never a guess.
    _showPendingMode() {
        const mode = this._pendingMode;
        if (!mode)
            return;
        if (!this._device.state || Date.now() - this._requestedAt > CONFIRM_MS) {
            this._pendingMode = null;
        } else if (this._device.state.mode === mode) {
            this._pendingMode = null;
            showOsd(this.icon(`mode-${mode}`), _(MODE_NAMES[mode]));
        }
    }

    _showArrival() {
        if (!this._settings.get_boolean('show-on-connect'))
            return;
        const {battery} = this._device.state;
        const text = PARTS.filter(([part]) => battery[part])
            .map(([part, name]) => `${_(name)} ${percent(battery[part].level)}`).join('   ');
        if (text)
            showOsd(this._indicator.toggle.gicon, text);
    }

    // D-Bus, used by the settings window.
    Send(command) {
        return this._device.send(JSON.parse(command));
    }

    get State() {
        const state = this._device?.state;
        return JSON.stringify(state ? {...state, name: this._device.name} : null);
    }
}
