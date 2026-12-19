ROV operator station
====================

``rovctl`` is the topside operator station for a small ROV: controller and keyboard input,
MAVLink flight control, an Arduino payload link (MNFLTY), multi-camera video, a remote admin
channel and an operator GUI. It was built in four phases; each page below explains what the
phase does and why it was designed that way.

.. toctree::
   :maxdepth: 2
   :caption: Phases

   phase1
   phase2
   phase3
   phase4
   testing

Architecture in one paragraph
-----------------------------

Every part of the program is a *service*: a thread that owns one job (poll the controller,
talk MAVLink, decode video ...). Services never call each other. They publish and subscribe
to messages on a small in-process *event bus*. This keeps each part testable on its own (the
tests drive services with a fake bus and fake hardware) and means a slow or crashed part cannot
block the others. The GUI is just one more subscriber that runs on the main thread.