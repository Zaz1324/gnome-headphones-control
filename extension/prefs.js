// SPDX-License-Identifier: AGPL-3.0-or-later
import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const BudsProxy = Gio.DBusProxy.makeProxyWrapper(
    `<node><interface name="org.gnome.Shell.Extensions.RedmiBuds">
      <method name="Send"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
      <property name="State" type="s" access="read"/>
    </interface></node>`);

const SIDES = [['left', 'Sol kulaklık'], ['right', 'Sağ kulaklık']];
const TAPS = [['single', 'Tek dokunma'], ['double', 'Çift dokunma'], ['triple', 'Üç dokunma'], ['long', 'Basılı tutma']];
const TAP_ACTIONS = [[8, 'Hiçbiri'], [1, 'Oynat / duraklat'], [3, 'Sonraki şarkı'], [2, 'Önceki şarkı'],
    [4, 'Sesi aç'], [5, 'Sesi kıs']];
const LONG_ACTIONS = [[8, 'Hiçbiri'], [6, 'Gürültü modunu değiştir'], [0, 'Sesli asistan']];
const CYCLES = [[7, 'Üç mod arasında'], [6, 'Engelleme ↔ şeffaf'], [3, 'Engelleme ↔ normal'], [5, 'Şeffaf ↔ normal']];
const SHORTCUTS = [['shortcut-cycle', 'Sıradaki moda geç'], ['shortcut-anc', 'Gürültü engelleme'],
    ['shortcut-adaptive', 'Uyarlamalı mod'], ['shortcut-off', 'Normal mod'], ['shortcut-transparency', 'Şeffaf mod'],
    ['shortcut-connect', 'Bağlan / bağlantıyı kes']];
const HISTORY_ROWS = 30;

function choiceRow(title, choices, onPick) {
    const row = new Adw.ComboRow({title, model: Gtk.StringList.new(choices.map(([, name]) => name))});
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
    const label = new Gtk.ShortcutLabel({disabled_text: 'Yok', valign: Gtk.Align.CENTER});
    row.add_suffix(label);
    const sync = () => (label.accelerator = settings.get_strv(key)[0] ?? '');
    settings.connect(`changed::${key}`, sync);
    sync();

    row.connect('activated', () => {
        const dialog = new Adw.AlertDialog({
            heading: title,
            body: 'Yeni tuşlara bas. Silmek için Backspace, vazgeçmek için Esc.',
        });
        dialog.add_response('cancel', 'Vazgeç');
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

        window.add(this._touchPage(buds));
        window.add(this._shortcutPage(settings, window));
        window.add(this._historyPage(settings));
    }

    _touchPage(buds) {
        const page = new Adw.PreferencesPage({title: 'Dokunma', icon_name: 'input-touchpad-symbolic'});
        const send = command => buds.SendAsync(JSON.stringify(command)).catch(logError);
        const hint = new Adw.PreferencesGroup();
        page.add(hint);

        const groups = SIDES.map(([side, title], index) => {
            const group = new Adw.PreferencesGroup({title});
            const rows = TAPS.map(([tap, name]) => {
                const row = choiceRow(name, tap === 'long' ? LONG_ACTIONS : TAP_ACTIONS,
                    action => send({gesture: [tap, side, action]}));
                group.add(row);
                return [tap, row];
            });
            const cycle = choiceRow('Basılı tutunca geçilen modlar', CYCLES, mask => send({cycle: [side, mask]}));
            group.add(cycle);
            page.add(group);
            return {group, index, rows, cycle};
        });

        const sync = () => {
            const state = JSON.parse(buds.State ?? 'null');
            const usable = !!state?.touch;
            hint.visible = !usable;
            hint.description = state
                ? 'Dokunma ataması şimdilik yalnızca Redmi Buds kulaklıklarda var.'
                : 'Dokunma ayarlarını değiştirmek için kulaklığı bağla.';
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
        const page = new Adw.PreferencesPage({title: 'Kısayollar', icon_name: 'input-keyboard-symbolic'});
        const group = new Adw.PreferencesGroup({
            title: 'Klavye kısayolları', description: 'Değiştirmek için satıra tıkla.',
        });
        for (const [key, title] of SHORTCUTS)
            group.add(shortcutRow(settings, key, title, window));
        page.add(group);
        return page;
    }

    _historyPage(settings) {
        const page = new Adw.PreferencesPage({title: 'Şarj', icon_name: 'battery-good-symbolic'});
        const view = new Adw.PreferencesGroup({title: 'Görünüm'});
        for (const [key, title] of [['show-percentage', 'Üst çubukta yüzdeyi göster'],
            ['show-on-connect', 'Bağlanınca şarjı ekranda göster']]) {
            const row = new Adw.SwitchRow({title});
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            view.add(row);
        }
        page.add(view);

        const entries = readHistory();
        const group = new Adw.PreferencesGroup({
            title: 'Şarj geçmişi',
            description: entries.length ? null : 'Kulaklık bağlandıkça burada birikecek.',
        });
        const parts = [['left', 'Sol'], ['right', 'Sağ'], ['case', 'Kutu'], ['single', 'Şarj']];
        const several = new Set(entries.map(({name}) => name).filter(Boolean)).size > 1;
        for (const entry of entries.slice(0, HISTORY_ROWS)) {
            group.add(new Adw.ActionRow({
                use_markup: false,      // before the title: device names may hold & or <
                title: GLib.DateTime.new_from_unix_local(entry.time).format('%-d %B, %H:%M') +
                    (several && entry.name ? `  ${entry.name}` : ''),
                subtitle: parts.filter(([part]) => Number.isInteger(entry[part]))
                    .map(([part, name]) => `${name} %${entry[part]}`).join('   '),
            }));
        }
        page.add(group);
        return page;
    }
}
