Testing
=======

Run from a clean virtual environment::

    python -m venv .venv
    .venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m pytest -q

The tests need no hardware: the input backend is a scriptable fake, MAVLink and the Arduino
are simulated, and the GUI runs with Qt's *offscreen* platform. They cover the mapping engine,
profiles, learn mode, binding conflicts, the status model, the log bridge, the payload
protocol, video reassembly, the admin channel and shutdown behaviour.