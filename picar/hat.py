"""Messages to the microcontroller on the Robot HAT, over I2C.

Register numbers and values follow SunFounder's robot-hat library.
"""

import os
import threading

ADDRESS = 0x14
I2C_SLAVE = 0x0703  # ioctl that selects the device address

PULSE = 0x20  # register of P0, the other PWM pins follow
# P0 to P3 share one timer: 72 MHz / 352 / 4095 gives the 50 Hz that servos need.
SERVO_PRESCALER, SERVO_PERIOD = 0x40, 0x44  # registers
SERVO_STEPS = 4095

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


def write(register, value):
    exchange([register, value >> 8, value & 0xFF])


def set_servo_timer():
    write(SERVO_PRESCALER, 352 - 1)
    write(SERVO_PERIOD, SERVO_STEPS)


def turn_servo(channel, angle):
    """Turn a servo on P0 to P3 to -90..90 degrees. Set the timer first."""
    microseconds = 1500 + angle * 1000 / 90  # 500..2500
    write(PULSE + channel, int(microseconds / 20000 * SERVO_STEPS))


def read_analog(channel):
    """Value of pin A0 to A4, 0 to 4095 for 0 to 3.3 V."""
    value = int.from_bytes(exchange([0x17 - channel, 0, 0], read=2), "big")
    if value > 4095:
        raise ValueError("not a 12-bit value")
    return value
