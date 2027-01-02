"""The two servos that turn the camera: pan (sideways) and tilt (up and down)."""

import threading
import time

from . import hat
from .car import clamp

# Degrees, limits of the PiCar-X. Positive is right and up.
PAN = (-90, 90)
TILT = (-35, 65)

PAN_CHANNEL = 0  # P0 on the HAT
TILT_CHANNEL = 1  # P1


class CameraMount:
    """Does not move, and does not know its position, until the first `look`."""

    def __init__(self):
        self._lock = threading.Lock()
        self._pan = self._tilt = None
        self._last = None  # time of the last successful move

    def look(self, pan, tilt):
        """Turn the camera. OSError if the HAT does not answer."""
        pan, tilt = clamp(pan, *PAN), clamp(tilt, *TILT)
        with self._lock:
            # Repeated after a pause, in case the HAT was switched off meanwhile.
            if self._last is None or time.monotonic() - self._last > 1:
                hat.set_servo_timer()
            self._last = None
            # Both servos are mounted the other way round.
            hat.turn_servo(PAN_CHANNEL, -pan)
            hat.turn_servo(TILT_CHANNEL, -tilt)
            self._pan, self._tilt = pan, tilt
            self._last = time.monotonic()

    def status(self):
        with self._lock:
            return {"pan": self._pan, "tilt": self._tilt}
