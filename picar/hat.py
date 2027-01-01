"""Messages to the microcontroller on the Robot HAT, over I2C.

Register numbers and values follow SunFounder's robot-hat library.
"""

import os
import threading

ADDRESS = 0x14
I2C_SLAVE = 0x0703  # ioctl that selects the device address

# A reading takes several messages, so nothing else may come in between.
_lock = threading.Lock()


def exchange(data, read=0):
    """Send bytes, then read `read` bytes. OSError if the HAT does not answer."""
    try:
        import fcntl
    except ImportError as error:  # Windows
        raise OSError("no I2C on this computer") from error

    with _lock:
        bus = os.open("/dev/i2c-1", os.O_RDWR)
        try:
            fcntl.ioctl(bus, I2C_SLAVE, ADDRESS)
            os.write(bus, bytes(data))
            return bytes(os.read(bus, 1)[0] for _ in range(read))
        finally:
            os.close(bus)
