# Recordings

Each file here is a pair of headphones somebody owns and has tried with this extension: the battery was right, and every
noise mode could be heard. `tests/test_recordings.py` replays all of them on every change.

Make one with `python3 tools/record.py "Brand Model"`. The steps are in
[CONTRIBUTING.md](../CONTRIBUTING.md#record-your-headphones). Please do not write or edit these files by hand.

| Field | Meaning |
|---|---|
| `model`, `system`, `date` | What was tried, on what, and when |
| `driver` | The file in `extension/helper/drivers/` that got an answer |
| `services` | Bluetooth services the headphones offer |
| `name` | Only if the driver needs the exact Bluetooth name |
| `steps` | `received`: bytes from the headphones; `switch`: a noise mode was chosen; `state`: what the extension has to show at this point |
