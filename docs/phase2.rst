Phase 2 - MAVLink and admin channel
===================================

What it does
------------

* :class:`rovctl.mavlink.service.MAVLinkService` connects to the autopilot, streams
  ``MANUAL_CONTROL`` from the input snapshots, arms/disarms, changes flight mode and publishes
  telemetry (armed, mode, depth, and from Phase 4 attitude and battery).
* ``admin_server.py`` (bottomside) and :class:`rovctl.admin.AdminService` (topside) give a
  small authenticated channel to check status and restart services or reboot the computer.

Design choices
--------------

**Fail safe.** If the vehicle heartbeat stops, the service sends neutral controls and reports
a failsafe. Control input older than ``input_timeout_s`` is treated as neutral.

**Commands are confirmed.** Arm and mode changes wait for the vehicle's reply or heartbeat
state and time out visibly instead of assuming success.

**Admin authentication.** Challenge/response with HMAC-SHA256 over a server nonce, using a
secret from the ``ROV_ADMIN_TOKEN`` environment variable, so the secret never appears in
config files or on the wire. The server only runs commands from a fixed allow-list of systemd
units; there is no shell. Keep the port on the tether network only.

**Dry run.** ``admin_server.py --dry-run`` lets the whole path be tested without touching a
real system.

.. automodule:: rovctl.mavlink.service
   :members:

.. automodule:: rovctl.admin
   :members: send_command, AdminService