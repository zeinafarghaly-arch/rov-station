Phase 1 - Core and input mapping
================================

What it does
------------

* Reads gamepads and the keyboard at a fixed rate (default 50 Hz) and publishes one
  :class:`~rovctl.core.messages.InputSnapshot` per tick.
* Maps raw axes, buttons, hats and keys to named *actions* (``surge``, ``arm`` ...) through
  JSON *profiles* in ``config/profiles``. Profiles can be switched and edited while running.
* Applies dead-zones, inversion, scaling and expo in a pure function
  (:func:`rovctl.input.mapper.map_inputs`) so the maths is unit-tested without hardware.

Design choices
--------------

**Event bus + services.** A bus with per-subscriber bounded queues means a slow consumer drops
its oldest messages instead of stalling the poller. Control data is "latest value wins", so
dropping stale samples is correct.

**Fixed-rate poller.** The poller sleeps to a deadline rather than a fixed delay, so jitter does
not accumulate, and it counts overruns for diagnosis.

**Profiles are data, not code.** Frozen dataclasses validated on load; a broken file produces
a notification and is ignored, never a crash. File watching and saving live in
``ProfileService`` so disk access never delays sampling.

**Hot-plug.** Controllers may be unplugged mid-dive; the poller retries and keeps keyboard
control working.

.. automodule:: rovctl.core.bus
   :members:

.. automodule:: rovctl.core.service
   :members:

.. automodule:: rovctl.input.mapper
   :members:

.. automodule:: rovctl.input.profiles
   :members:
   :exclude-members: from_dict, to_dict

.. automodule:: rovctl.input.poller
   :members: