"""The car interface, a simulated car, and the controller that keeps it safe."""

import math
import threading
import time

MAX_SPEED = 100  # percent, negative is backward
MAX_ANGLE = 30  # degrees, negative is left (PiCar-X steering limit)


class SimulatedCar:
    """Stands in for the hardware. A real car needs the same name and methods."""

    name = "simulated"

    def drive(self, speed, angle):
        print(f"[sim] drive speed={speed:g} angle={angle:g}")

    def stop(self):
        print("[sim] stop")


def clamp(value, low, high):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("value must be a finite number")
    return max(low, min(high, value))


class Controller:
    """Limits commands and stops the car when they stop arriving.

    A lost Wi-Fi connection must not leave the car driving, so every drive
    command is only valid for `timeout` seconds and has to be repeated.
    """

    def __init__(self, car, timeout=1.0):
        self.car = car
        self.timeout = timeout
        self._lock = threading.Lock()
        self._speed = 0.0
        self._angle = 0.0
        self._deadline = None  # None while the car is stopped
        self._closed = threading.Event()
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    def drive(self, speed, angle):
        speed = clamp(speed, -MAX_SPEED, MAX_SPEED)
        angle = clamp(angle, -MAX_ANGLE, MAX_ANGLE)
        with self._lock:
            if self._closed.is_set():
                return
            changed = (speed, angle) != (self._speed, self._angle)
            # Set first, so the watchdog also covers a car that fails halfway.
            self._deadline = time.monotonic() + self.timeout
            if changed:
                self.car.drive(speed, angle)
                self._speed, self._angle = speed, angle

    def stop(self):
        with self._lock:
            self._stop()

    def _stop(self):
        self.car.stop()
        self._speed = self._angle = 0.0
        self._deadline = None

    def status(self):
        with self._lock:
            return {"car": self.car.name, "speed": self._speed, "angle": self._angle}

    def close(self):
        with self._lock:
            self._closed.set()
            self._stop()

    def _watch(self):
        while not self._closed.wait(self.timeout / 10):
            with self._lock:
                if self._deadline is not None and time.monotonic() > self._deadline:
                    try:
                        self._stop()
                    except Exception as error:  # keep the watchdog alive and retry
                        print(f"watchdog could not stop the car: {error!r}")
