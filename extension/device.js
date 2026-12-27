// SPDX-License-Identifier: AGPL-3.0-or-later
// Follows the paired buds in BlueZ and runs the helper while they are connected.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';

const DEVICE = 'org.bluez.Device1';
const NAME = /redmi buds/i;
const CONNECT_ATTEMPTS = 3;
const CONNECT_TIMEOUT_MS = 45000;
const RESTART_SECONDS = [4, 10, 30, 60];

Gio._promisify(Gio.DBusObjectManagerClient, 'new_for_bus');
Gio._promisify(Gio.DBusProxy.prototype, 'call');
Gio._promisify(Gio.DataInputStream.prototype, 'read_line_async');

export function readLastLevels() {
    const path = GLib.build_filenamev([GLib.get_user_state_dir(), 'redmi-buds', 'last.json']);
    try {
        return JSON.parse(new TextDecoder().decode(GLib.file_get_contents(path)[1]));
    } catch {
        return {};
    }
}

/** Emits 'changed' on any update and 'arrived' with the first reading of a new connection. */
export class BudsDevice extends EventEmitter {
    constructor(helperPath) {
        super();
        this._helperPath = helperPath;
        this._cancellable = new Gio.Cancellable();
        this.last = readLastLevels();
        this.state = null;
        this.connecting = false;
        this.failed = false;
        this._start().catch(e => this._report(e));
    }

    get present() {
        return !!this._proxy;
    }

    get name() {
        return this._property('Alias') ?? 'Redmi Buds';
    }

    get connected() {
        return this._property('Connected') ?? false;
    }

    _property(name) {
        return this._proxy?.get_cached_property(name)?.deepUnpack();
    }

    async _start() {
        this._manager = await Gio.DBusObjectManagerClient.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START,
            'org.bluez', '/', null, this._cancellable);
        this._managerIds = [
            this._manager.connect('object-added', () => this._sync()),
            this._manager.connect('object-removed', () => this._sync()),
            this._manager.connect('interface-added', () => this._sync()),
            this._manager.connect('interface-removed', () => this._sync()),
            this._manager.connect('interface-proxy-properties-changed', (_m, _o, proxy) => {
                if (proxy.g_interface_name === DEVICE)
                    this._sync();
            }),
        ];
        this._sync(true);
    }

    _pickDevice() {
        const get = (proxy, name) => proxy.get_cached_property(name)?.deepUnpack();
        const buds = this._manager.get_objects()
            .map(object => object.get_interface(DEVICE))
            .filter(proxy => proxy && get(proxy, 'Paired') &&
                (NAME.test(get(proxy, 'Name') ?? '') || NAME.test(get(proxy, 'Alias') ?? '')));
        return buds.find(proxy => get(proxy, 'Connected')) ?? buds[0] ?? null;
    }

    _sync(initial = false) {
        this._proxy = this._pickDevice();
        const address = this.connected ? this._property('Address') : null;
        if (address !== this._address) {
            this._address = address;
            this._stopHelper();
            this.state = null;
            if (address) {
                this.failed = false;
                this._announce = !initial;
                this._restarts = 0;
                this._startHelper();
            }
        }
        this.emit('changed');
    }

    _startHelper() {
        const process = Gio.Subprocess.new(['python3', this._helperPath, this._address],
            Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE);
        this._helper = process;
        this._readStates(process).catch(e => this._report(e)).finally(() => {
            if (this._helper !== process)
                return;
            // Still connected but the channel dropped: try again a little later.
            this._helper = null;
            const delay = RESTART_SECONDS[Math.min(this._restarts++, RESTART_SECONDS.length - 1)];
            this._restartId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, delay, () => {
                this._restartId = 0;
                this._startHelper();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    async _readStates(process) {
        const output = new Gio.DataInputStream({base_stream: process.get_stdout_pipe()});
        const decoder = new TextDecoder();
        while (true) {
            // eslint-disable-next-line no-await-in-loop
            const [line] = await output.read_line_async(GLib.PRIORITY_DEFAULT, this._cancellable);
            if (line === null || this._helper !== process)
                return;
            this.state = JSON.parse(decoder.decode(line));
            this._restarts = 0;
            const time = Math.floor(Date.now() / 1000);
            for (const [part, value] of Object.entries(this.state.battery)) {
                if (value)
                    this.last[part] = {...value, time};
            }
            this.emit('changed');
            if (this._announce) {
                this._announce = false;
                this.emit('arrived');
            }
        }
    }

    _stopHelper() {
        if (this._restartId)
            GLib.source_remove(this._restartId);
        this._restartId = 0;
        const helper = this._helper;
        this._helper = null;
        helper?.force_exit();
    }

    /** Live level, or the last one seen with `live: false`. */
    level(part) {
        const live = this.state?.battery[part];
        if (live)
            return {...live, live: true};
        return this.last[part] ? {...this.last[part], charging: false, live: false} : null;
    }

    send(command) {
        if (!this._helper || !this.state)
            return false;
        try {
            this._helper.get_stdin_pipe().write_all(
                new TextEncoder().encode(`${JSON.stringify(command)}\n`), null);
            return true;
        } catch (e) {
            this._report(e);
            return false;
        }
    }

    async toggleConnection() {
        if (!this._proxy || this.connecting)
            return;
        if (this.connected) {
            await this._call('Disconnect');
            return;
        }
        this.connecting = true;
        this.failed = false;
        this.emit('changed');
        try {
            // The first attempt after boot or resume can stall inside BlueZ's
            // service lookup; the next one skips that step and goes through.
            for (let i = 0; i < CONNECT_ATTEMPTS && !this.connected; i++) {
                try {
                    // eslint-disable-next-line no-await-in-loop
                    await this._call('Connect');
                    break;
                } catch (e) {
                    if (this._cancellable.is_cancelled())
                        return;
                    if (i === CONNECT_ATTEMPTS - 1 && !this.connected) {
                        this.failed = true;
                        this._report(e);
                    }
                }
            }
        } finally {
            this.connecting = false;
            if (!this._cancellable.is_cancelled())
                this.emit('changed');
        }
    }

    _call(method) {
        return this._proxy.call(method, null, Gio.DBusCallFlags.NONE, CONNECT_TIMEOUT_MS, this._cancellable);
    }

    _report(error) {
        if (!error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
            console.warn(`Redmi Buds: ${error.message}`);
    }

    destroy() {
        this._cancellable.cancel();
        this._address = null;
        this._stopHelper();
        this._managerIds?.forEach(id => this._manager.disconnect(id));
        this._managerIds = null;
        this._manager = null;
        this._proxy = null;
        this.disconnectAll();
    }
}
