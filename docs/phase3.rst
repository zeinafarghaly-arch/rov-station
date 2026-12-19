Phase 3 - Payloads (MNFLTY) and video
=====================================

What it does
------------

* **MNFLTY** is a tiny framed serial protocol (start byte, length, sequence, type, data,
  CRC-8) between the bottomside computer and an Arduino driving two grippers and two pumps.
  ``bottomside/mnflty_bridge.py`` exposes the serial port as a TCP socket; the topside
  :class:`rovctl.payload.service.PayloadService` talks to it.
* ``bottomside/camera_streamer.py`` sends up to four cameras as JPEG over UDP, split into small
  chunks. :class:`rovctl.video.viewer.VideoService` reassembles and decodes them and reports
  per-camera online/offline.

Design choices
--------------

**CRC and sequence numbers** detect corrupted or lost frames on a noisy serial line. The
Arduino answers every command so the topside knows whether it really happened.

**Link states** (disconnected / bridge / ready) distinguish "bridge unreachable" from
"bridge up but Arduino silent", which matters when debugging at the pool.

**UDP video.** A late frame is useless, so the viewer favours low latency: incomplete frames
are discarded, and a restarted streamer is recognised by a time-based frame id and accepted
again after a short gap.

**One warning, not a flood.** Reconnect attempts back off exponentially and log once.

.. automodule:: rovctl.payload.protocol
   :members:

.. automodule:: rovctl.payload.service
   :members:

.. automodule:: rovctl.video.viewer
   :members: