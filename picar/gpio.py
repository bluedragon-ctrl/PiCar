"""Pins of the Raspberry Pi itself, through the Linux GPIO character device.

See <linux/gpio.h>. An open pin stays reserved until its file is closed.
"""

import os
import struct

CHIP = "/dev/gpiochip0"  # the 40-pin header of a Raspberry Pi 5
GET_LINE, GET_VALUES, SET_VALUES = 0xC250B407, 0xC010B40E, 0xC010B40F
INPUT, OUTPUT, BOTH_EDGES, PULL_DOWN = 1 << 2, 1 << 3, 3 << 4, 1 << 9
REQUEST = struct.Struct("=64I32sQI260xI24xi")  # pins, name, flags, ..., count, fd
VALUES = struct.Struct("=QQ")  # bits, mask


def _ioctl(file, code, data):
    try:
        from fcntl import ioctl
    except ImportError as error:  # Windows
        raise OSError("no GPIO on this computer") from error
    return ioctl(file, code, data)


def open_pin(pin, flags):
    """File of a GPIO pin. An output starts low."""
    chip = os.open(CHIP, os.O_RDWR | getattr(os, "O_CLOEXEC", 0))
    try:
        request = REQUEST.pack(pin, *[0] * 63, b"picar", flags, 0, 1, 0)
        return REQUEST.unpack(_ioctl(chip, GET_LINE, request))[-1]
    finally:
        os.close(chip)


def get(file):
    return VALUES.unpack(_ioctl(file, GET_VALUES, VALUES.pack(0, 1)))[0]


def put(file, high):
    _ioctl(file, SET_VALUES, VALUES.pack(int(high), 1))
