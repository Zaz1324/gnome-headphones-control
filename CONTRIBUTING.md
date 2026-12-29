# Contributing

Everyone can contribute: headphones, bug fixes, translations, documentation.
English is preferred, Turkish is fine too. *Türkçe de yazabilirsin.*

| You have | You can | Coding |
|---|---|---|
| Headphones from the [supported list](README.md#supported-headphones) | [Record your model](#record-your-headphones) | no |
| Headphones that are not in the list | [Report them](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose), or [add the brand](#adding-a-brand) | no / yes |
| Another first language | [Check a translation](#adding-a-language) | no |
| Cinnamon, MATE, LXQt, Budgie, Waybar or another desktop | Try the tray icon and [report](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose) what happens, good or bad | no |

What is needed most is in [WANTED.md](WANTED.md).

## Record your headphones

Most drivers were written without the headphones at hand. You have them, so you can find out whether the driver
is right. One command tries everything and writes a small file. From then on the tests replay that file on every
change, so your model keeps working.

It takes about five minutes. You need Linux with Python 3 and BlueZ (`bluetoothctl`), but not GNOME.

1. Fork the repository on GitHub, then:
   ```bash
   git clone https://github.com/YOUR-NAME/gnome-headphones-control.git
   cd gnome-headphones-control
   git switch -c my-headphones
   ```
2. Connect your headphones. Only one program can talk to them, so click **Quit** in the tray icon if you use it.
   With the GNOME extension, turn that off for a moment:
   ```bash
   gnome-extensions disable headphones-control@zaz1324.github.io
   ```
3. Start the recording with your brand and model:
   ```bash
   python3 tools/record.py "Sony WH-1000XM4"
   ```
   It shows the battery, switches through the noise modes and asks you whether each one was right.
   Answer what you really see and hear.
4. **Everything was right:** there is a new file in `recordings/`. Look at it, then send it:
   ```bash
   python3 -m unittest discover -s tests
   git add recordings
   git commit -m "Record Sony WH-1000XM4"
   git push -u origin my-headphones
   ```
   and open a pull request.

   **Something was wrong, or nothing answered:** the command prints a short report instead. Paste it into a
   [headphone report](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose). This is just as useful.
5. Start the tray icon again from your applications menu, or turn the extension on:
   ```bash
   gnome-extensions enable headphones-control@zaz1324.github.io
   ```

**Privacy.** The file holds the model, your system versions, the Bluetooth services of the headphones and only those
messages the result depends on. Serial numbers and other text are blanked where possible, and the command shows
you any text that is left. It stops if a Bluetooth address would remain. Nothing is sent anywhere by itself.

## Sending code

1. Fork the repository and create a branch: `git switch -c my-fix`
2. Make your change and run the tests: `python3 -m unittest discover -s tests`
3. Push the branch to your fork and open a pull request against `main`.

Nobody else writes to `main` directly. Every pull request goes through the automatic tests and is merged
once the owner ([Zaz1324](https://github.com/Zaz1324)) approves it.

## Trying it out

The extension keeps the channel busy, so turn it off first, then run the helper by hand:

```bash
gnome-extensions disable headphones-control@zaz1324.github.io
bluetoothctl devices Connected
python3 extension/helper/budsd.py AA:BB:CC:DD:EE:FF "Headphone name" --status
```

`desktop/headphonectl` runs straight from the repository, also as `desktop/headphonectl tray`.
For changes to the GNOME extension run `./install.sh`, then log out and back in.

You need no headphones to work on the interface. These use a pretend Bluetooth service and leave your session alone:

```bash
python3 -m unittest discover -s tests       # drivers, tray icon, headphonectl
python3 tests/run_shell.py picture.png      # the extension in a real GNOME Shell, with a picture of the menu
```

GitHub runs the extension in GNOME 46 to 51 and shows the tray icon in KDE Plasma and XFCE for every pull request.

## Adding a brand

1. Add a file to `extension/helper/drivers/` with a subclass of `Driver` from `base.py`.
   The shortest example is `moondrop.py`.
2. Add the class to `BRANDS` in `drivers/__init__.py`.
3. Add tests to `tests/`.
4. If you have the headphones, [record them](#record-your-headphones). The recording is the best test there is.
5. Add the model to the table in `README.md`. If you could not try it, add it to `WANTED.md` too.

## Adding a language

The interface follows the system language. Copy `extension/po/tr.po` to `extension/po/<language code>.po`
and translate the `msgstr` lines, or correct an existing file.
Keep placeholders such as `{n}` and `{name}`. The tests tell you if a text is missing.
Only Turkish has been checked by a native speaker, so reading through an existing file helps a lot.

## Rules

- The helper uses only the Python standard library, and the extension never goes online.
- Code taken from other projects needs a license compatible with AGPL-3.0 (GPL-3.0, AGPL-3.0, MIT, BSD,
  Apache-2.0) and an entry in `CREDITS.md`.
- Your contribution is published under AGPL-3.0-or-later.
