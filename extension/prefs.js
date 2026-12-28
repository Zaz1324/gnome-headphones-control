// SPDX-License-Identifier: AGPL-3.0-or-later
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences, gettext as _} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const BudsProxy = Gio.DBusProxy.makeProxyWrapper(
    `<node><interface name="org.gnome.Shell.Extensions.RedmiBuds">
      <method name="Send"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
      <property name="State" type="s" access="read"/>
    </interface></node>`);

const N_ = text => text;     // marks text that is translated where it is shown
const SIDES = [['left', N_('Left earbud')], ['right', N_('Right earbud')]];
const TAPS = [['single', N_('Single tap')], ['double', N_('Double tap')], ['triple', N_('Triple tap')], ['long', N_('Press and hold')]];
const TAP_ACTIONS = [[8, N_('None')], [1, N_('Play / pause')], [3, N_('Next track')], [2, N_('Previous track')],
    [4, N_('Volume up')], [5, N_('Volume down')]];
const LONG_ACTIONS = [[8, N_('None')], [6, N_('Switch noise mode')], [0, N_('Voice assistant')]];
const CYCLES = [[7, N_('All three modes')], [6, N_('ANC ↔ transparency')], [3, N_('ANC ↔ off')], [5, N_('Transparency ↔ off')]];
const SHORTCUTS = [['shortcut-cycle', N_('Next noise mode')], ['shortcut-anc', N_('Noise cancelling')],
    ['shortcut-adaptive', N_('Adaptive mode')], ['shortcut-off', N_('Noise control off')], ['shortcut-transparency', N_('Transparency mode')],
    ['shortcut-connect', N_('Connect / disconnect')]];
const HISTORY_ROWS = 30;

function choiceRow(title, choices, onPick) {
    const row = new Adw.ComboRow({title, model: Gtk.StringList.new(choices.map(([, name]) => _(name)))});
    let updating = false;
    row.connect('notify::selected', () => {
        if (!updating && row.selected < choices.length)
            onPick(choices[row.selected][0]);
    });
    row.setCode = code => {
        const index = choices.findIndex(([c]) => c === code);
        updating = true;
        row.selected = index < 0 ? Gtk.INVALID_LIST_POSITION : index;
        updating = false;
    };
    return row;
}

function shortcutRow(settings, key, title, window) {
    const row = new Adw.ActionRow({title, activatable: true});
    const label = new Gtk.ShortcutLabel({disabled_text: _('None'), valign: Gtk.Align.CENTER});
    row.add_suffix(label);
    const sync = () => (label.accelerator = settings.get_strv(key)[0] ?? '');
    settings.connect(`changed::${key}`, sync);
    sync();

    row.connect('activated', () => {
        const dialog = new Adw.AlertDialog({
            heading: title,
            body: _('Press the new keys. Backspace clears the shortcut, Esc cancels.'),
        });
        dialog.add_response('cancel', _('Cancel'));
        const keys = new Gtk.EventControllerKey({propagation_phase: Gtk.PropagationPhase.CAPTURE});
        keys.connect('key-pressed', (_c, keyval, _keycode, state) => {
            const mask = state & Gtk.accelerator_get_default_mod_mask() & ~Gdk.ModifierType.LOCK_MASK;
            if (!mask && keyval === Gdk.KEY_Escape) {
                dialog.close();
            } else if (!mask && keyval === Gdk.KEY_BackSpace) {
                settings.set_strv(key, []);
                dialog.close();
            } else {
                const isFunctionKey = keyval >= Gdk.KEY_F1 && keyval <= Gdk.KEY_F35;
                const strong = mask & ~Gdk.ModifierType.SHIFT_MASK;
                const lower = Gdk.keyval_to_lower(keyval);
                if ((strong || isFunctionKey) && Gtk.accelerator_valid(lower, mask)) {
                    settings.set_strv(key, [Gtk.accelerator_name(lower, mask)]);
                    dialog.close();
                }
            }
            return Gdk.EVENT_STOP;
        });
        dialog.add_controller(keys);
        // Otherwise the shell keeps combinations such as Super+… for itself.
        const surface = window.get_surface();
        surface.inhibit_system_shortcuts?.(null);
        dialog.connect('closed', () => surface.restore_system_shortcuts?.());
        dialog.present(window);
    });
    return row;
}

function readHistory() {
    const path = GLib.build_filenamev([GLib.get_user_state_dir(), 'redmi-buds', 'history.jsonl']);
    try {
        return new TextDecoder().decode(GLib.file_get_contents(path)[1])
            .trim().split('\n').map(line => JSON.parse(line)).reverse();
    } catch {
        return [];
    }
}

export default class RedmiBudsPreferences extends ExtensionPreferences {
    async fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(560, 720);

        const buds = await new Promise((resolve, reject) => {
            new BudsProxy(Gio.DBus.session, 'org.gnome.Shell', '/org/gnome/Shell/Extensions/RedmiBuds',
                (proxy, error) => error ? reject(error) : resolve(proxy));
        });

        window.add(this._historyPage(settings));
        window.add(this._shortcutPage(settings, window));
        window.add(this._touchPage(buds));      // last: only some headphones have it
    }

    _touchPage(buds) {
        const page = new Adw.PreferencesPage({title: _('Touch'), icon_name: 'input-touchpad-symbolic'});
        const send = command => buds.SendAsync(JSON.stringify(command)).catch(logError);
        const hint = new Adw.PreferencesGroup();
        page.add(hint);

        const groups = SIDES.map(([side, title], index) => {
            const group = new Adw.PreferencesGroup({title: _(title)});
            const rows = TAPS.map(([tap, name]) => {
                const row = choiceRow(_(name), tap === 'long' ? LONG_ACTIONS : TAP_ACTIONS,
                    action => send({gesture: [tap, side, action]}));
                group.add(row);
                return [tap, row];
            });
            const cycle = choiceRow(_('Modes that press and hold goes through'), CYCLES, mask => send({cycle: [side, mask]}));
            group.add(cycle);
            page.add(group);
            return {group, index, rows, cycle};
        });

        const sync = () => {
            const state = JSON.parse(buds.State ?? 'null');
            const usable = !!state?.touch;
            hint.visible = !usable;
            hint.description = state
                ? _('Touch controls can only be changed on Redmi Buds for now.')
                : _('Connect the headphones to change their touch controls.');
            for (const {group, index, rows, cycle} of groups) {
                group.visible = usable || !state;
                group.sensitive = usable;
                if (!usable)
                    continue;
                for (const [tap, row] of rows) {
                    row.setCode(state.gestures[tap]?.[index]);
                }
                cycle.setCode(state.cycle?.[index]);
                cycle.visible = state.gestures.long?.[index] === 6;
            }
        };
        buds.connect('g-properties-changed', sync);
        sync();
        return page;
    }

    _shortcutPage(settings, window) {
        const page = new Adw.PreferencesPage({title: _('Shortcuts'), icon_name: 'input-keyboard-symbolic'});
        const group = new Adw.PreferencesGroup({
            title: _('Keyboard shortcuts'), description: _('Click a row to change it.'),
        });
        for (const [key, title] of SHORTCUTS)
            group.add(shortcutRow(settings, key, _(title), window));
        page.add(group);
        return page;
    }

    _historyPage(settings) {
        const page = new Adw.PreferencesPage({title: _('Battery'), icon_name: 'battery-good-symbolic'});
        const view = new Adw.PreferencesGroup({title: _('Appearance')});
        for (const [key, title] of [['show-percentage', _('Show the percentage in the top bar')],
            ['show-on-connect', _('Show battery levels on screen when connecting')]]) {
            const row = new Adw.SwitchRow({title});
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            view.add(row);
        }
        page.add(view);

        const entries = readHistory();
        const group = new Adw.PreferencesGroup({
            title: _('Battery history'),
            description: entries.length ? null : _('Fills up as you use your headphones.'),
        });
        const parts = [['left', N_('Left')], ['right', N_('Right')], ['case', N_('Case')], ['single', N_('Battery')]];
        const several = new Set(entries.map(({name}) => name).filter(Boolean)).size > 1;
        for (const entry of entries.slice(0, HISTORY_ROWS)) {
            group.add(new Adw.ActionRow({
                use_markup: false,      // before the title: device names may hold & or <
                title: GLib.DateTime.new_from_unix_local(entry.time).format('%-d %B, %H:%M') +
                    (several && entry.name ? `  ${entry.name}` : ''),
                subtitle: parts.filter(([part]) => Number.isInteger(entry[part]))
                    .map(([part, name]) => `${_(name)} ${_('{n}%').replace('{n}', entry[part])}`).join('   '),
            }));
        }
        page.add(group);
        return page;
    }
}
