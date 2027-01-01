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

# P0 to P3 share one timer: 72 MHz / 352 / 4095 gives the 50 Hz that servos need.
PULSE, PRESCALER, PERIOD = 0x20, 0x40, 0x44  # registers
STEPS = 4095


def _write(register, value):
    hat.exchange([register, value >> 8, value & 0xFF])


def _turn(channel, angle):
    microseconds = 1500 + angle * 1000 / 90  # -90..90 degrees is 500..2500
    _write(PULSE + channel, int(microseconds / 20000 * STEPS))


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
                _write(PRESCALER, 352 - 1)
                _write(PERIOD, STEPS)
            self._last = None
            # Both servos are mounted the other way round.
            _turn(PAN_CHANNEL, -pan)
            _turn(TILT_CHANNEL, -tilt)
            self._pan, self._tilt = pan, tilt
            self._last = time.monotonic()

    def status(self):
        with self._lock:
            return {"pan": self._pan, "tilt": self._tilt}
