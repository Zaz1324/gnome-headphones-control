# Wanted

**Do you own one of these?** You can help in about five minutes, without writing code:
[record your headphones](CONTRIBUTING.md#record-your-headphones).

## Headphones nobody has tried yet

The drivers exist, but they were written from the documentation of other open-source projects. Models in a row
mostly work alike, so **the first recording in a row helps most**. Every further model is welcome too.

| Brand | Models that work alike | Please check |
|---|---|---|
| Sony | WH-1000XM2, XM3, XM4; WI-SP600N | Battery, noise modes |
| Sony | WH-1000XM5, XM6; WH-CH720N | Battery, noise modes |
| Sony | ULT WEAR | Battery, noise modes |
| Sony | WF-1000XM3, XM4 | Both earbuds and case, noise modes |
| Sony | WF-1000XM5, WF-SP800N, LinkBuds S | Both earbuds and case, noise modes |
| Sony | WF-C510, WF-C700N, WF-C710N | Both earbuds and case, noise modes |
| Sony | LinkBuds, WF-C500, WI-C100 | Battery |
| Apple | AirPods Pro 1/2/3, AirPods 4 ANC, AirPods 5 | Case level, adaptive mode |
| Apple | AirPods Max | Battery, noise modes |
| Apple | AirPods 1/2/3/4 | Both earbuds and case |
| Samsung | Galaxy Buds Pro, 2, 2 Pro, FE, Core, 3, 3 Pro, 3 FE, 4, 4 Pro | Both earbuds and case, noise modes |
| Samsung | Galaxy Buds Live | Noise modes |
| Samsung | Galaxy Buds, Buds+ | Battery, ambient sound |
| Soundcore | Liberty 3 Pro, Liberty 4 NC | Battery, noise modes |
| Soundcore | Q30, Life Tune, Life Tune XR | Battery, noise modes |
| Soundcore | Space One | Battery, noise modes |
| Soundcore | R50i NC, Sport X20 | Battery, noise modes |
| Soundcore | A30i | Adaptive mode |
| Soundcore | A2 NC, A3i, P2 Mini, P3, P3i, P30i, P31i, P40i, P41i, P42i | Battery, noise modes |
| Soundcore | A1, AeroFit 2, K20i, P2, P2i, P20i, V20i | Battery |
| Nothing / CMF | Ear (1), Ear (2), Ear (a), Ear (stick) | Battery, noise modes |
| Nothing / CMF | CMF Buds 2, 2a, 2 Plus, Pro 2 | Battery, noise modes |
| Huawei / Honor | FreeBuds, FreeLace, FreeClip, HONOR Earbuds | Battery, and which noise modes appear |
| Xiaomi Redmi | Redmi Buds 3 Pro, 5 Pro, 6, 6 Pro | Battery, noise modes |
| Xiaomi Redmi | Redmi Buds 4 Active, 6 Active, 6 Play, 8 Active, 8 Lite | Battery |
| Oppo / realme | Enco Air, Air2, Buds2; realme Buds T100, T110, T200, Air6 Pro | Battery, noise modes |
| Bose | QC 35 | Battery, noise cancelling on and off |
| Bose | NC 700 | Battery |
| EarFun | Air Pro 4, Free Pro 3, Air S | Battery, noise modes |
| Moondrop | Space Travel 2, 2 Ultra | Noise modes |

Xiaomi Redmi Buds 6 Lite works on real hardware and still needs its recording.

## Brands without a driver

JBL, Beats, OnePlus, Google Pixel Buds, Jabra, Sennheiser and others show one battery value, or three if they support
Google Fast Pair.

- **No coding:** run `python3 tools/record.py "Brand Model"` anyway. Either Fast Pair answers and your model is
  recorded, or you get a list of its services to paste into a
  [headphone report](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose).
- **Coding:** if an open-source project already documents the protocol, a driver can be short: Moondrop,
  Bose and EarFun take fewer than 100 lines each.
  See [Adding a brand](CONTRIBUTING.md#adding-a-brand).

## Translations to read through

Arabic, Chinese (Simplified), French, German, Italian, Japanese, Portuguese, Russian and Spanish have not been checked
by a native speaker. The files are in `extension/po/`, about ten minutes each.

## Desktops

The tray icon is tried automatically in KDE Plasma and XFCE. Reports from Cinnamon, MATE, LXQt, Budgie, Waybar, Sway,
Hyprland and COSMIC are welcome, with a picture if you can.

## Packages

The `.deb` is built here. Packages for the AUR, Fedora COPR, the openSUSE Build Service and Nix are missing.
`tools/stage.py ROOT /usr --system` puts every file in its place, so a package recipe is mostly a list of dependencies:
Python 3.10, PyGObject and BlueZ.
