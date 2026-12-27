# Contributing

Everyone can contribute: bug fixes, new headphones, translations, documentation.
English is preferred, Turkish is fine too. *Türkçe de yazabilirsin.*

## Sending code

1. Fork the repository and create a branch: `git switch -c my-fix`
2. Make your change and run the tests: `python3 -m unittest discover -s tests`
3. Push the branch to your fork and open a pull request against `main`.

Nobody else writes to `main` directly. Every pull request goes through the automatic tests and is merged
once the owner ([Zaz1324](https://github.com/Zaz1324)) approves it.

You can help without writing code:
[report how your headphones do](https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose).
Only the Redmi Buds 6 Lite has been tested on real hardware, so every report is useful.

## Trying it out

The extension keeps the channel busy, so turn it off first, then run the helper by hand:

```bash
gnome-extensions disable headphones-control@zaz1324.github.io
bluetoothctl devices Connected
python3 extension/helper/budsd.py AA:BB:CC:DD:EE:FF "Headphone name" --status
```

For interface changes run `./install.sh`, then log out and back in.

## Adding a brand

1. Add a file to `extension/helper/drivers/` with a subclass of `Driver` from `base.py`.
   The shortest example is `moondrop.py`.
2. Add the class to `BRANDS` in `drivers/__init__.py`.
3. Add tests to `tests/`, with data recorded from a real device if you can.
4. Add the model to the table in `README.md`. Say so if you could not try it.

## Adding a language

The interface follows the system language. Copy `extension/po/tr.po` to `extension/po/<language code>.po`
and translate the `msgstr` lines, or correct an existing file.
Keep placeholders such as `{n}` and `{name}`. The tests tell you if a text is missing.

## Rules

- The helper uses only the Python standard library, and the extension never goes online.
- Code taken from other projects needs a license compatible with AGPL-3.0 (GPL-3.0, AGPL-3.0, MIT, BSD,
  Apache-2.0) and an entry in `CREDITS.md`.
- Your contribution is published under AGPL-3.0-or-later.
