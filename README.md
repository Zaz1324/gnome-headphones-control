# Headphones Control for GNOME

**Battery levels and noise cancelling for Bluetooth headphones and earbuds, in the quick settings menu of
Ubuntu and other GNOME desktops.** One extension for AirPods, Samsung Galaxy Buds, Sony WH/WF, Soundcore,
Nothing, Huawei FreeBuds, Redmi Buds and more, without the phone app.

[Türkçe](README.tr.md)

<img src="docs/menu.png" width="372" alt="Quick settings menu showing left, right and case battery, and buttons for ANC, off and ambient sound">

- **Battery** of the left earbud, right earbud and case, or one value for over-ear headphones.
  The last levels are kept with their time, so you can look them up later.
- **Noise control**: noise cancelling (ANC), adaptive, off and transparency, whichever your headphones have.
- **Keyboard shortcuts**: `Super+Shift+N` switches the noise mode. All shortcuts can be changed.
- **Connect and disconnect** with one click, with automatic retries when the first attempt stalls.
- **Several headphones**: the one connected last comes first, the others are one click away.
- **Touch controls** can be reassigned on Redmi Buds.

It is light: a small Python helper runs only while headphones are connected. No account, no internet access.

## Install

Needs GNOME 49 or 50 and Python 3. Tried on Ubuntu 26.04 with GNOME 50. No root needed.

```bash
git clone https://github.com/Zaz1324/gnome-headphones-control.git
cd gnome-headphones-control
./install.sh
```

Then log out and back in. To uninstall, run `./install.sh remove`.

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

### How do I see my AirPods battery on Ubuntu or Linux?
Pair them in the Bluetooth settings, install this extension and open quick settings. Left, right and case are
shown separately. The case reports its level only while an earbud is inside, otherwise you see the last known value.

### Can I switch noise cancelling on Linux without the phone app?
Yes, for the models marked under *Noise control*: from the menu or with a keyboard shortcut.

### My headphones are not in the list. Does it still work?
JBL, Pixel Buds, OnePlus, Beats, Jabra, Sennheiser and others get connect/disconnect and the single battery value
that the system knows. If they support Google Fast Pair, left, right and case can appear separately.
Noise modes cannot be changed on them.

### Does it work on Fedora, Arch or Debian?
It uses only GNOME Shell, BlueZ and Python, so it should wherever GNOME is version 49 or 50. Only Ubuntu was tried.
It does not work on KDE or other desktops.

### I want every feature of my brand's app
This extension covers battery and noise control. For more, see [LibrePods](https://github.com/librepods-org/librepods)
(AirPods), [GalaxyBudsClient](https://github.com/timschneeb/GalaxyBudsClient) (Samsung) and
[OpenFreebuds](https://github.com/melianmiko/OpenFreebuds) (Huawei).

### Which languages does it speak?
It follows the system language: English, Arabic, Chinese (Simplified), French, German, Italian, Japanese, Portuguese,
Russian, Spanish and Turkish, and English everywhere else. Apart from Turkish, the translations have not been checked
by native speakers yet; corrections in `extension/po/` are welcome.

## How it works

| File | Job |
|---|---|
| `extension/extension.js` | Menu, top bar icon, shortcuts |
| `extension/device.js` | Watches BlueZ, runs the helper while headphones are connected |
| `extension/prefs.js` | Settings window |
| `extension/helper/budsd.py` | Connection, history, commands |
| `extension/helper/drivers/` | One driver per brand |
| `extension/po/` | Translations |

The history stays on your computer, in `~/.local/state/redmi-buds/`.

## Contributing

The easiest way to help is to [record your headphones](CONTRIBUTING.md#record-your-headphones). Code, translations and
reports are welcome too: [CONTRIBUTING.md](CONTRIBUTING.md). What is missing most is in [WANTED.md](WANTED.md).

## License

AGPL-3.0-or-later, some drivers GPL-3.0. Sources and authors are in [CREDITS.md](CREDITS.md).
Brand names only describe compatibility. This project is not affiliated with any manufacturer.
