# rov-station (`rovctl`)

Topside operator station for a small ROV: controller/keyboard input, MAVLink flight control,
Arduino payloads (grippers, pumps), multi-camera video, a remote admin channel and an operator
GUI.

## Setup

Python 3.10+ (tested on 3.13 and 3.14).

```powershell
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

```
python -m rovctl                  # operator GUI
python -m rovctl --headless       # console only (add --monitor for live input)
```

Useful options: `--backend fake` (no controller needed), `--profile NAME`, `--log-level DEBUG`.
Local settings go in `config/local.json` (merged over `config/default.json`), for example the
bottomside address.

### Try it without hardware

```
python -m tools.simulate_vehicle                                     # fake autopilot
python -m bottomside.camera_streamer --synthetic 3 --dest 127.0.0.1:5600  # fake cameras
python -m tools.simulate_mcu                                         # fake Arduino
python -m bottomside.mnflty_bridge --serial socket://127.0.0.1:5003 --listen 127.0.0.1
python -m rovctl
```

(with `"payload": {"host": "127.0.0.1"}` in `config/local.json` for the bridge).

### Bottomside

`admin_server.py`, `mnflty_bridge.py` and `camera_streamer.py` run on the ROV computer. The
admin channel needs a secret: `export ROV_ADMIN_TOKEN=...` (16+ characters) on both sides.
Never commit it. Keep the admin port on the tether network only.

### Arduino

Open `arduino/` in the Arduino IDE, select **Arduino Uno**, Verify, Upload.

## Tests

```
python -m pytest -q
python -m ruff check .
```

## Documentation

```
python -m pip install sphinx
python -m sphinx -b html docs docs/_build/html
```

Open `docs/_build/html/index.html`.

## Layout

| Path                                | Contents                                       |
| ----------------------------------- | ---------------------------------------------- |
| `rovctl/core`                       | event bus, services, config, messages, logging |
| `rovctl/input`                      | pollers, mapping engine, profiles, learn mode  |
| `rovctl/mavlink`, `rovctl/admin.py` | flight control, admin client                   |
| `rovctl/payload`, `rovctl/video`    | MNFLTY client, video viewer                    |
| `rovctl/gui`                        | operator GUI                                   |
| `config/`                           | defaults and controller profiles               |
| `docs/`                             | Sphinx documentation                           |
