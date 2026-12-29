// SPDX-License-Identifier: AGPL-3.0-or-later
// Follows paired headphones in BlueZ and runs the helper while one is connected.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {gettext as _} from 'resource:///org/gnome/shell/extensions/extension.js';
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';

const DEVICE = 'org.bluez.Device1';
const BATTERY = 'org.bluez.Battery1';
const TRANSPORT = 'org.bluez.MediaTransport1';
const ICONS = ['audio-headset', 'audio-headphones'];
const CONNECT_ATTEMPTS = 3;
const CONNECT_TIMEOUT_MS = 45000;
const RETRY_PAUSE_MS = 2000;               // BlueZ drops a failed link about this much later
const AUDIO_WAIT_SECONDS = 30;             // some headsets never open a music channel
const RESTART_SECONDS = [4, 10, 30, 60];    // then settle for BlueZ's own battery level

Gio._promisify(Gio.DBusObjectManagerClient, 'new_for_bus');
Gio._promisify(Gio.DBusProxy.prototype, 'call');
Gio._promisify(Gio.DataInputStream.prototype, 'read_line_async');
Gio._promisify(Gio.File.prototype, 'load_contents_async');

async function readLastLevels(cancellable) {
    const path = GLib.build_filenamev([GLib.get_user_state_dir(), 'redmi-buds', 'last.json']);
    try {
        const [bytes] = await Gio.File.new_for_path(path).load_contents_async(cancellable);
        return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
        return {};      // nothing recorded yet
    }
}

const property = (proxy, name) => proxy?.get_cached_property(name)?.recursiveUnpack();

/** Emits 'changed' on any update and 'arrived' with the first reading of a new connection. */
export class Headphones extends EventEmitter {
    constructor(helperPath, settings) {
        super();
        this._settings = settings;
        this._helperPath = helperPath;
        this._cancellable = new Gio.Cancellable();
        this._last = {};
        this._connectedNow = new Set();
        this.others = [];
        this.state = null;
        this.connecting = false;
        this.failed = false;
        this._start().catch(e => this._report(e));
    }

    get present() {
        return !!this._proxy;
    }

    get name() {
        return property(this._proxy, 'Alias') ?? _('Headphones');
    }

    get connected() {
        return property(this._proxy, 'Connected') ?? false;
    }

    /** Linked, but without sound so far. */
    get waitingForAudio() {
        return !!this._audioWaitId;
    }

    /** Levels last seen on the current device, by part. */
    get last() {
        return this._last[property(this._proxy, 'Address')] ?? {};
    }

    /** A headset with one battery, as opposed to two earbuds and a case. */
    get single() {
        const battery = this.state?.battery ?? this.last;
        return !battery.left && !battery.right && !battery.case;
    }

    async _start() {
        this._last = await readLastLevels(this._cancellable);
        this._manager = await Gio.DBusObjectManagerClient.new_for_bus(
            Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START,
            'org.bluez', '/', null, this._cancellable);
        this._managerIds = [
            this._manager.connect('object-added', () => this._sync()),
            this._manager.connect('object-removed', () => this._sync()),
            this._manager.connect('interface-added', () => this._sync()),
            this._manager.connect('interface-removed', () => this._sync()),
            this._manager.connect('interface-proxy-properties-changed', (_m, _o, proxy) => {
                if ([DEVICE, BATTERY].includes(proxy.g_interface_name))
                    this._sync();
            }),
        ];
        this._sync(true);
    }

    // The headphones connected last win; without any, the ones used last.
    _pickDevice(initial) {
        const paired = this._manager.get_objects()
            .map(object => object.get_interface(DEVICE))
            .filter(proxy => property(proxy, 'Paired') && ICONS.includes(property(proxy, 'Icon')));
        const address = proxy => property(proxy, 'Address');
        const connected = paired.filter(proxy => property(proxy, 'Connected'));
        const arrived = initial ? null : connected.find(proxy => !this._connectedNow.has(address(proxy)));
        this._connectedNow = new Set(connected.map(address));

        const preferred = this._address ?? this._settings.get_string('last-device');
        const byAddress = list => list.find(proxy => address(proxy) === preferred);
        const pick = arrived ?? byAddress(connected) ?? connected[0] ?? byAddress(paired) ?? paired[0] ?? null;
        this.others = paired.filter(proxy => proxy !== pick)
            .map(proxy => ({name: property(proxy, 'Alias'), connect: () => this._connectTo(proxy)}));
        return pick;
    }

    _sync(initial = false) {
        this._proxy = this._pickDevice(initial);
        const address = this.connected ? property(this._proxy, 'Address') : null;
        if (address !== this._address) {
            this._address = address;
            this._stopHelper();
            this._stopAudioWait();
            this.state = null;
            this._restarts = 0;
            if (address) {
                this.failed = false;
                this._announce = !initial;
                this._settings.set_string('last-device', address);
                this._waitForAudio();
            }
        }
        if (this._audioWaitId && this._hasAudio(this._proxy)) {
            this._stopAudioWait();
            this.failed = false;
            this._startHelper();
        }
        this._forwardLevel();
        this.emit('changed');
    }

    _hasAudio(proxy) {
        const inside = `${proxy.g_object_path}/`;
        return this._manager.get_objects().some(object =>
            object.get_object_path().startsWith(inside) && object.get_interface(TRANSPORT));
    }

    // The helper's channel keeps the link up. While BlueZ is stuck on its way to
    // the audio channel, that would stop it from dropping the link and starting over.
    _waitForAudio() {
        this._audioWaitId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, AUDIO_WAIT_SECONDS, () => {
            if (this.connecting)
                return GLib.SOURCE_CONTINUE;
            this._audioWaitId = 0;
            this._startHelper();
            this.emit('changed');
            return GLib.SOURCE_REMOVE;
        });
    }

    _stopAudioWait() {
        if (this._audioWaitId)
            GLib.source_remove(this._audioWaitId);
        this._audioWaitId = 0;
    }

    // For headphones without an open protocol, BlueZ's own reading is all there is.
    _forwardLevel() {
        const level = property(this._manager.get_interface(this._proxy?.g_object_path ?? '/', BATTERY), 'Percentage');
        // BlueZ may drop the reading a moment after the connection itself.
        if (level === undefined || !this._address)
            return;
        if (this._helper && level !== this._forwarded) {
            this._forwarded = level;
            this._write({level});
        }
        // Show it at once while a helper that failed is waiting for its next try.
        if (this._restarts > 0 && (!this.state || this.state.driver === 'bluez')) {
            const battery = {single: {level, charging: false}};
            this._setState({driver: 'bluez', modes: [], mode: null, touch: false, battery});
        }
    }

    _setState(state) {
        this.state = state;
        const time = Math.floor(Date.now() / 1000);
        const last = this._last[this._address] ??= {};
        for (const [part, value] of Object.entries(state.battery)) {
            if (value)
                last[part] = {...value, time};
        }
        this.emit('changed');
        if (this._announce) {
            this._announce = false;
            this.emit('arrived');
        }
    }

    _startHelper() {
        const uuids = property(this._proxy, 'UUIDs') ?? [];
        const args = ['python3', this._helperPath, this._address, this.name, uuids.join(',')];
        if (this._restarts > RESTART_SECONDS.length)
            args.push('--basic');
        let process;
        try {
            process = Gio.Subprocess.new(args,
                Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE);
        } catch (e) {
            this._report(e);        // no Python: BlueZ's level is still worth showing
            this._restarts++;
            this._forwardLevel();
            return;
        }
        this._helper = process;
        this._forwarded = undefined;
        this._forwardLevel();
        this._readStates(process).catch(e => this._report(e)).finally(() => {
            process.force_exit();       // it may still run if its output made no sense
            if (this._helper !== process)
                return;
            // Still connected but the channel dropped: try again a little later.
            this._helper = null;
            const delay = RESTART_SECONDS[Math.min(this._restarts++, RESTART_SECONDS.length - 1)];
            this._forwardLevel();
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
            this._restarts = 0;
            this._setState(JSON.parse(decoder.decode(line)));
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
        return !!this.state && this._write(command);
    }

    _write(command) {
        if (!this._helper)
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
        if (this.connected)
            await this._call(this._proxy, 'Disconnect');
        else
            await this._connectTo(this._proxy);
    }

    async _connectTo(proxy) {
        if (this.connecting)
            return;
        this.connecting = true;
        this.failed = false;
        this.emit('changed');
        try {
            // The first attempt after boot or resume can stall inside BlueZ's
            // service lookup; the next one skips that step and goes through.
            for (let i = 0; i < CONNECT_ATTEMPTS && !this._hasAudio(proxy); i++) {
                try {
                    // eslint-disable-next-line no-await-in-loop
                    await this._call(proxy, 'Connect');
                    break;
                } catch (e) {
                    if (this._cancellable.is_cancelled())
                        return;
                    if (this._hasAudio(proxy))
                        break;
                    if (i === CONNECT_ATTEMPTS - 1) {
                        this.failed = true;
                        this._report(e);
                    } else {
                        // eslint-disable-next-line no-await-in-loop
                        await this._pause(RETRY_PAUSE_MS);
                    }
                }
            }
        } finally {
            this.connecting = false;
            if (!this._cancellable.is_cancelled())
                this.emit('changed');
        }
    }

    _pause(ms) {
        return new Promise(resolve => {
            this._pauseId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
                this._pauseId = 0;
                resolve();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    _call(proxy, method) {
        return proxy.call(method, null, Gio.DBusCallFlags.NONE, CONNECT_TIMEOUT_MS, this._cancellable);
    }

    _report(error) {
        if (!error.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
            console.warn(`Headphones Control: ${error.message}`);
    }

    destroy() {
        this._cancellable.cancel();
        this._address = null;
        this._stopHelper();
        this._stopAudioWait();
        if (this._pauseId)
            GLib.source_remove(this._pauseId);
        this._pauseId = 0;
        this._managerIds?.forEach(id => this._manager.disconnect(id));
        this._managerIds = null;
        this._manager = null;
        this._proxy = null;
        this._settings = null;
        this.disconnectAll();
    }
}
