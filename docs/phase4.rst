Phase 4 - Operator GUI
======================

The GUI is built with **PySide6 (Qt)**. It was chosen because it is a real, supported
toolkit with tabs, docks, tables and image widgets, installs from a normal wheel on
Windows, and can run headless (``QT_QPA_PLATFORM=offscreen``) so the GUI can be tested in
continuous integration.

Requirements map
----------------

====  ==========================================================================
R6    Bindings tab: any controller button/axis/hat or key to any action
R7    "Learn input" button: press the input you want to bind
R9    Conflicting bindings are highlighted, listed in a warning, and block saving
R10   Tabs (Operate, Bindings, Admin), flight-mode list, payload panel, docks
R11   Camera grid, 2x2 by default, "Camera Offline" placeholder
R12   Status panel, alert bar, log panel with severity filter, log file
R13   GUI thread never touched by other threads
R16   Clean shutdown, verified by ``tests/test_shutdown.py``
R28   All four payloads from mappings and from the GUI panel
====  ==========================================================================

Thread safety (R13)
-------------------

Qt widgets may only be used from the main thread. Services run in their own threads, so the
window never lets them near a widget. Instead the window owns two bus subscriptions and a
``QTimer`` on the GUI thread drains them every 30 ms. Everything a service wants to show
arrives as a message and is applied in that timer callback.

Video uses a separate queue of 8 frames that drops the oldest, and the timer keeps only the
newest frame per camera, so a burst of frames cannot freeze the interface. Disk work (saving a
profile) is done by ``ProfileService`` via a bus message, never in the GUI thread.

Learn mode (R7)
---------------

``Detector`` (``rovctl/input/learn.py``) reuses the poller's own view of the hardware, so a
learned input is exactly what the mapper will later see. It ignores anything already held or
off-centre when learning starts. While learning, and until the input is released, the poller
feeds the mapper neutral input; learning the button bound to *arm* cannot arm the vehicle.

Conflicts (R9)
--------------

``BindingDraft`` (``rovctl/gui/bindings.py``) holds the profile being edited. Two rows on
the same physical input are a conflict: they are never silently replaced, the rows turn red,
a warning lists them, and *Save* refuses until they are resolved. Axis inputs only accept axis
actions and buttons only button actions.

Keyboard
--------

Qt keys are forwarded to the poller as ``GUI_KEY`` events, so the keyboard and controller go
through one mapping engine. Keys typed in text boxes are ignored, releases are always sent, and
losing focus releases every key, so no key can stay stuck.

Status and logging (R12)
------------------------

``StatusModel`` is pure logic (no Qt) and fully unit-tested. A link is *green* only while fresh
data keeps arriving (telemetry < 2 s old, camera frames < 2 s, admin status < 15 s); a 5 s
start-up grace shows grey instead of red. Failures raise an alert bar. A logging handler puts
every log record on the bus; the log panel colours and filters them by severity, and the
normal rotating log file receives every record too.

Clean shutdown (R16)
--------------------

Closing the window (or Ctrl+C / SIGTERM) stops every service, joins its thread and closes
sockets. The bottomside scripts treat SIGTERM like Ctrl+C and close their sockets and serial
port in ``finally`` blocks. Tests check that no service or thread is left and that the video
UDP port can be bound again straight afterwards.

Not implemented
---------------

A free-text "connection target" selector was not added; R10 asks for payloads, a connection
target *or* a flight mode, and the GUI provides payloads, flight mode and admin commands.

.. automodule:: rovctl.gui.bindings
   :members:

.. automodule:: rovctl.gui.status
   :members:

.. automodule:: rovctl.input.learn
   :members:

.. automodule:: rovctl.gui.window
   :members: KeyForwarder, MainWindow, run_gui