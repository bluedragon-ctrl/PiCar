"""The car interface, a simulated car, and the controller that keeps it safe."""

import math
import threading
import time

MAX_SPEED = 100  # percent, negative is backward
MAX_ANGLE = 30  # degrees, negative is left (PiCar-X steering limit)


class SimulatedCar:
    """Stands in for the hardware, see `hatcar.py` for the real car."""

    name = "simulated"

    def drive(self, speed, angle):
        print(f"[sim] drive speed={speed:g} angle={angle:g}")

    def steer(self, angle):
        print(f"[sim] steer angle={angle:g}")

    def stop(self, angle=0):
        """Stop the motors, then turn the steering to `angle`."""
        print(f"[sim] stop angle={angle:g}")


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
        self._kept = 0.0  # steering angle to return to after each drive
        self._deadline = None  # None while the car is stopped
        self._unsure = False  # a command failed, so the car may do something else
        self._closed = threading.Event()
        self._watchdog = threading.Thread(target=self._watch, daemon=True)
        self._watchdog.start()

    def drive(self, speed, angle):
        speed = clamp(speed, -MAX_SPEED, MAX_SPEED)
        angle = clamp(angle, -MAX_ANGLE, MAX_ANGLE)
        with self._lock:
            if self._closed.is_set():
                return
            changed = self._unsure or (speed, angle) != (self._speed, self._angle)
            # Set first, so the watchdog also covers a car that fails halfway.
            self._deadline = time.monotonic() + self.timeout
            if changed:
                self._unsure = True
                self.car.drive(speed, angle)
                self._unsure = False
                self._speed, self._angle = speed, angle

    def steer(self, angle):
        """Turn the steering and keep it there, also after the car stops."""
        angle = clamp(angle, -MAX_ANGLE, MAX_ANGLE)
        with self._lock:
            if self._closed.is_set():
                return
            if self._deadline is None:  # else the next drive or stop turns it
                self.car.steer(angle)
                self._angle = angle
            self._kept = angle

    def stop(self):
        with self._lock:
            self._stop()

    def _stop(self):
        self._deadline = time.monotonic()  # if this fails, the watchdog repeats it
        self._unsure = True
        self.car.stop(self._kept)
        self._unsure = False
        self._speed = 0.0
        self._angle = self._kept
        self._deadline = None

    def status(self):
        with self._lock:
            return {
                "car": self.car.name,
                "speed": self._speed,
                "angle": self._angle,
                "kept_angle": self._kept,
            }

    def close(self):
        with self._lock:
            self._closed.set()
            self._kept = 0.0
            for _ in range(10):  # the watchdog has ended, so repeat it here
                try:
                    return self._stop()
                except OSError as error:
                    print(f"could not stop the car: {error!r}")
                    time.sleep(0.05)

    def _watch(self):
        while not self._closed.wait(self.timeout / 10):
            with self._lock:
                if self._deadline is not None and time.monotonic() > self._deadline:
                    try:
                        self._stop()
                    except Exception as error:  # keep the watchdog alive and retry
                        print(f"watchdog could not stop the car: {error!r}")
