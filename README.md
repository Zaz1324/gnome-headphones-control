# Headphones Control for Linux

**See the battery of your earbuds and switch noise cancelling, on any Linux desktop.**
AirPods, Samsung Galaxy Buds, Sony WH/WF, Soundcore, Nothing, Huawei FreeBuds, Redmi Buds and more, without the phone app.

[![test](https://github.com/Zaz1324/gnome-headphones-control/actions/workflows/test.yml/badge.svg)](https://github.com/Zaz1324/gnome-headphones-control/actions/workflows/test.yml)
· [Türkçe](README.tr.md)

| KDE Plasma, tray icon | GNOME, quick settings |
|---|---|
| <img src="docs/kde.png" width="400" alt="Tray menu in KDE Plasma: battery of both earbuds and the case, noise modes, disconnect"> | <img src="docs/demo.gif" width="300" alt="GNOME quick settings: battery of the left earbud, right earbud and case, and switching between noise cancelling, transparency and off"> |

*Taken in the automatic tests, with pretend headphones*

- **Battery** of the left earbud, right earbud and case, or one value for over-ear headphones, and a warning when it gets low
- **Noise control**: noise cancelling (ANC), adaptive, off and transparency, whichever your headphones have
- **Connect and disconnect** with one click, with automatic retries when the first attempt stalls
- **Every desktop**: a tray icon for KDE Plasma, Cinnamon, XFCE, MATE, LXQt and others, a quick settings
  extension for GNOME, and the `headphonectl` command for everything else
- **Light and private**: Python and D-Bus, no GTK or Qt window in the background. No account, no internet access

## Install

**Ubuntu, Debian, Linux Mint, Pop!_OS and other Debian based systems** ([Ubuntu 22.04, Debian 12 or newer](#does-it-work-on-my-system)):

```bash
wget https://github.com/Zaz1324/gnome-headphones-control/releases/latest/download/headphones-control.deb
sudo apt install ./headphones-control.deb
```

**Fedora, Arch, openSUSE and all others**, without root:

```bash
git clone https://github.com/Zaz1324/gnome-headphones-control.git
cd gnome-headphones-control
./install.sh
```

Log out and back in. The tray icon starts by itself.

**On GNOME** (46 to 51) you can use the quick settings extension instead of the tray icon. `install.sh` turns it on for you.
After installing the `.deb`, turn it on with:

```bash
gnome-extensions enable headphones-control@zaz1324.github.io
```

To uninstall: `sudo apt remove headphones-control`, or `./install.sh remove`.

## In the terminal

```console
$ headphonectl
Redmi Buds 6 Lite
  Left      85%
  Right     72%
  Case      40%  charging
  Mode     off  (anc, off, transparency)
$ headphonectl mode anc
anc
```

| Command | What it does |
|---|---|
| `headphonectl` | Battery levels and noise mode, `status --json` for scripts |
| `headphonectl next` | Next noise mode. Bind it to a key in your desktop's keyboard settings |
| `headphonectl mode anc` | One mode: `anc`, `adaptive`, `off`, `transparency` |
| `headphonectl connect`, `disconnect` | The headphones used last |
| `headphonectl waybar` | Live output for Waybar |

<details><summary>Waybar module</summary>

```jsonc
"custom/headphones": {
    "exec": "headphonectl waybar",
    "return-type": "json",
    "format": "🎧 {}",
    "hide-empty-text": true,
    "on-click": "headphonectl next",
    "restart-interval": 5
}
```
</details>

## Supported headphones

> **Only the Redmi Buds 6 Lite has been tested on real hardware.** The other drivers are ported from the
> open-source projects listed in [CREDITS.md](CREDITS.md) and tested with recorded or hand-made data.
> They are expected to work, not guaranteed.
>
> **Do you own another model? [Record it in about five minutes](CONTRIBUTING.md#record-your-headphones), no coding needed.**
> The tests then make sure it keeps working. [Models we are looking for](WANTED.md)

| Brand | Models | Battery | Noise control |
|---|---|---|---|
| Apple | AirPods Pro 1/2/3, AirPods 4 ANC, AirPods 5, AirPods Max | ✓ | ✓ |
| Apple | AirPods 1/2/3/4 | ✓ | – |
| Samsung | Galaxy Buds, Buds+, Live, Pro, FE, Core, 2, 2 Pro, 3, 3 Pro, 3 FE, 4, 4 Pro | ✓ | ✓ |
| Sony | WH-1000XM2, XM3, XM4, XM5, XM6, WH-CH720N, ULT WEAR, WI-SP600N, WF-1000XM3, XM4, XM5, WF-SP800N, WF-C510, WF-C700N, WF-C710N, LinkBuds S | ✓ | ✓ |
| Sony | LinkBuds, WF-C500, WI-C100 | ✓ | – |
| Soundcore (Anker) | Liberty 3 Pro, Liberty 4 NC, Life Tune, Life Tune XR, Q30, Space One, Sport X20, A30i, R50i NC, A2 NC, A3i, P2 Mini, P3, P3i, P30i, P31i, P40i, P41i, P42i | ✓ | ✓ |
| Soundcore (Anker) | A1, AeroFit 2, K20i, P2, P2i, P20i, V20i | ✓ | – |
| Nothing / CMF | Ear (1), Ear (2), Ear (a), CMF Buds 2, 2a, 2 Plus, Pro 2 | ✓ | ✓ |
| Nothing | Ear (stick) | ✓ | – |
| Huawei / Honor | FreeBuds 4i, 5i, 6i, 7, 7i, Pro to Pro 5, SE 4 ANC, Studio; FreeLace Pro, Pro 2; FreeClip; HONOR Earbuds 2, S2, X10 Pro | ✓ | if the headphones report it |
| Huawei | FreeBuds 3, SE, SE 2, FreeClip 2 | ✓ | – |
| Xiaomi Redmi | Redmi Buds 3 Pro, 5 Pro, 6, **6 Lite (tested)**, 6 Pro | ✓ | ✓ |
| Xiaomi Redmi | Redmi Buds 4 Active, 6 Active, 6 Play, 8 Active, 8 Lite | ✓ | – |
| Oppo / realme | realme Buds Air6 Pro, T200 | ✓ | ✓ |
| Oppo / realme | Enco Air, Air2, Buds2; realme Buds T100, T110 | ✓ | – |
| Bose | QC 35 | ✓ | ANC / off |
| Bose | NC 700 | ✓ | – |
| EarFun | Air Pro 4, Free Pro 3 | ✓ | ✓ |
| EarFun | Air S | ✓ | – |
| Moondrop | Space Travel 2, 2 Ultra | one value | ✓ |

## Questions

### Does it work on my system?
These are tried automatically on every change, with pretend headphones:

| | Tried |
|---|---|
| GNOME extension | GNOME 46, 47, 48, 49, 50, 51 |
| Tray icon in a real panel | KDE Plasma 6, XFCE |
| Tray icon and `headphonectl` | Debian 12 and 13, Ubuntu 22.04 and 24.04, Fedora, Arch, openSUSE Tumbleweed |

Cinnamon, MATE, LXQt, Budgie and Waybar use the same tray standard (StatusNotifierItem) but were not tried yet.
[Tell us how it went](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose).
GNOME itself shows no tray icons without an extension such as AppIndicator, which Ubuntu has built in.

### How do I see my AirPods battery on Linux?
Pair them in the Bluetooth settings, install this and click the tray icon. Left, right and case are shown separately.
The case reports its level only while an earbud is inside, otherwise you see the last known value.

### Can I switch noise cancelling on Linux without the phone app?
Yes, for the models marked under *Noise control*: from the menu, with a middle click on the tray icon, or with `headphonectl next` on a key.

### My headphones are not in the list. Does it still work?
JBL, Pixel Buds, OnePlus, Beats, Jabra, Sennheiser and others get connect/disconnect and the single battery value
that the system knows. If they support Google Fast Pair, left, right and case can appear separately.
Noise modes cannot be changed on them. [Help us add them](WANTED.md).

### How is it different from BudsLink or LibrePods?
[BudsLink](https://github.com/maniacx/BudsLink) and [LibrePods](https://github.com/librepods-org/librepods) are bigger apps
that offer more settings for the brands they cover, such as equalizers and ear detection. If you want those, use them.
This one stays small: battery and noise control for many brands, in the panel you already have and in the terminal.
For Samsung see also [GalaxyBudsClient](https://github.com/timschneeb/GalaxyBudsClient), for Huawei
[OpenFreebuds](https://github.com/melianmiko/OpenFreebuds). Only one of these programs can talk to the headphones at a time.

### Which languages does it speak?
It follows the system language: English, Arabic, Chinese (Simplified), French, German, Italian, Japanese, Portuguese,
Russian, Spanish and Turkish. Apart from Turkish, the translations have not been checked
by native speakers yet; corrections in `extension/po/` are welcome.

## How it works

| Folder | Job |
|---|---|
| `extension/helper/` | Talks to the headphones. One small driver per brand in `drivers/` |
| `desktop/` | Tray icon and `headphonectl` |
| `extension/` | GNOME extension, translations |
| `tests/` | Drivers against recorded data, everything else against a pretend Bluetooth service |

The battery history stays on your computer, in `~/.local/state/redmi-buds/`.

## Contributing

The easiest way to help is to [record your headphones](CONTRIBUTING.md#record-your-headphones): about five minutes, no coding.
Code, translations and reports are welcome too: [CONTRIBUTING.md](CONTRIBUTING.md). What is missing most is in [WANTED.md](WANTED.md).

## License

AGPL-3.0-or-later, some drivers GPL-3.0. Sources and authors are in [CREDITS.md](CREDITS.md).
Brand names only describe compatibility. This project is not affiliated with any manufacturer.
