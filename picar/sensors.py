"""The sensors that look at the surroundings: ultrasonic distance and grayscale."""

import os
import select
import struct
import threading
import time
from collections import deque

from . import hat

GRAYSCALE_CHANNELS = (0, 1, 2)  # A0 to A2 on the HAT: left, middle, right

TRIGGER, ECHO = 27, 22  # GPIO numbers of D2 and D3 on the HAT
SPEED_OF_SOUND = 34300  # cm/s
MAX_CM = 400  # the sensor does not measure further

# Linux GPIO character device, see <linux/gpio.h>. The kernel notes the time of
# each edge, so the measurement does not depend on how fast Python reacts.
CHIP = "/dev/gpiochip0"  # the 40-pin header of a Raspberry Pi 5
GET_LINE, GET_VALUES, SET_VALUES = 0xC250B407, 0xC010B40E, 0xC010B40F
INPUT, OUTPUT, BOTH_EDGES, PULL_DOWN = 1 << 2, 1 << 3, 3 << 4, 1 << 9
REQUEST = struct.Struct("=64I32sQI260xI24xi")  # pins, name, flags, ..., count, fd
VALUES = struct.Struct("=QQ")  # bits, mask
EVENT = struct.Struct("=QI36x")  # nanoseconds, kind
RISING, FALLING = 1, 2


def _open_pin(chip, pin, flags):
    from fcntl import ioctl

    request = REQUEST.pack(pin, *[0] * 63, b"picar", flags, 0, 1, 0)
    return REQUEST.unpack(ioctl(chip, GET_LINE, request))[-1]


def _wait_for(echo, kind, timeout):
    """Time of the next edge of this kind in nanoseconds, None if it never comes."""
    deadline = time.monotonic() + timeout
    while select.select([echo], [], [], max(0, deadline - time.monotonic()))[0]:
        nanoseconds, found = EVENT.unpack(os.read(echo, EVENT.size))
        if found == kind:
            return nanoseconds
    return None


def _echo_seconds():
    """Send a ping and measure the answer. None if the answer does not end.

    OSError if the sensor does not react at all.
    """
    try:
        from fcntl import ioctl
    except ImportError as error:  # Windows
        raise OSError("no GPIO on this computer") from error

    pins = []
    chip = os.open(CHIP, os.O_RDWR | os.O_CLOEXEC)
    try:
        pins.append(_open_pin(chip, TRIGGER, OUTPUT))  # starts low
        pins.append(_open_pin(chip, ECHO, INPUT | BOTH_EDGES | PULL_DOWN))
        trigger, echo = pins
        if VALUES.unpack(ioctl(echo, GET_VALUES, VALUES.pack(0, 1)))[0]:
            raise OSError("the echo pin is already high")
        ioctl(trigger, SET_VALUES, VALUES.pack(1, 1))
        time.sleep(0.00001)
        ioctl(trigger, SET_VALUES, VALUES.pack(0, 1))
        start = _wait_for(echo, RISING, 0.03)
        if start is None:
            raise OSError("no answer from the ultrasonic sensor")
        end = _wait_for(echo, FALLING, 0.25)
        return None if end is None else (end - start) / 1e9
    finally:
        for file in (*pins, chip):
            os.close(file)


def _distance():
    """`cm` is None if nothing is in range."""
    seconds = _echo_seconds()
    cm = None if seconds is None else seconds * SPEED_OF_SOUND / 2
    return {"cm": None if cm is None or cm > MAX_CM else round(cm, 1)}


def _grayscale():
    """Left, middle, right: 0 to 4095, higher is brighter."""
    return [hat.read_analog(channel) for channel in GRAYSCALE_CHANNELS]


def _try(reading):
    try:
        return reading()
    except (OSError, ValueError):
        return None


class GroundHistory:
    """Grayscale readings in even steps, newest first. A failed reading is None.

    Has its own thread, so that slow pings and slow Wi-Fi do not change the steps.
    It runs only while someone asks: after `idle` seconds it stops and forgets.
    """

    def __init__(self, step=0.1, seconds=10, idle=5.0):
        self.step = step
        self.idle = idle
        self._lock = threading.Lock()
        self._rows = deque(maxlen=round(seconds / step))
        self._asked = 0.0
        self._thread = None

    def read(self):
        with self._lock:
            self._asked = time.monotonic()
            if self._thread is None:
                self._rows.clear()
                self._rows.appendleft(_try(_grayscale))
                self._thread = threading.Thread(target=self._record, daemon=True)
                self._thread.start()
            return list(self._rows)

    def _record(self):
        due = time.monotonic()
        while True:
            due += self.step
            time.sleep(max(0, due - time.monotonic()))
            row = _try(_grayscale)
            with self._lock:
                if time.monotonic() - self._asked > self.idle:
                    self._thread = None
                    return
                self._rows.appendleft(row)


class Sensors:
    """Shares readings between all open pages. A sensor that fails gives None.

    `max_age` also keeps pings apart, so that an old echo is not taken for a new one.
    """

    def __init__(self, max_age=0.1):
        self.max_age = max_age
        self._lock = threading.Lock()
        self._distance = None
        self._time = None
        self._ground = GroundHistory()

    def read(self):
        with self._lock:
            if self._time is None or time.monotonic() - self._time > self.max_age:
                self._distance = _try(_distance)
                self._time = time.monotonic()
            distance = self._distance
        rows = self._ground.read()
        return {"distance": distance, "grayscale": rows[0], "grayscale_history": rows}
