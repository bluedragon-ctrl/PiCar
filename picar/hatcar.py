"""The real car: steering servo and two rear motors on the Robot HAT V4.

Pins and values follow SunFounder's picar-x and robot-hat libraries.
"""

from . import gpio, hat

STEERING_CHANNEL = 2  # P2 on the HAT
STEERING_CENTER = 0  # degrees to add so that the wheels point straight ahead

# Left and right motor: PWM channel (P13, P12), GPIO of the direction pin (D4, D5),
# and its level for forward. The motors are mounted mirrored.
MOTORS = ((13, 23, False), (12, 24, True))

# P12 to P15 share one timer: 72 MHz / 10 / 4095 is about 1.8 kHz.
PRESCALER, PERIOD = 0x43, 0x47  # registers
STEPS = 4095


def _power(channel, percent):
    hat.write(hat.PULSE + channel, int(percent / 100 * STEPS))


class HatCar:
    """Sets the motors to zero at the start, and moves nothing until `drive` or `steer`.

    With `motors=False` only the steering works and the wheels never turn.
    """

    def __init__(self, motors=True):
        self.name = "real" if motors else "steering only"
        self.motors = motors
        self._pins = None  # files of the direction pins
        self._forward = None  # direction that is set, None while stopped
        self._steered = False
        try:
            self.stop()  # motors keep running if an earlier run was killed
        except OSError as error:
            print(f"the HAT does not answer: {error!r}")

    def drive(self, speed, angle):
        """OSError if the HAT does not answer."""
        if self.motors:
            self._run(speed)
        self.steer(angle)

    def stop(self, angle=0):
        self._forward = None
        failed = None
        for channel, _, _ in MOTORS:  # the second one even if the first one fails
            try:
                _power(channel, 0)
            except OSError as error:
                failed = error
        if failed:
            raise failed
        if self._steered:
            self.steer(angle)

    def steer(self, angle):
        self._steered = True
        hat.set_servo_timer()  # every time: the HAT may have been off meanwhile
        hat.turn_servo(STEERING_CHANNEL, angle + STEERING_CENTER)

    def _set_direction(self, speed):
        # Power off first, so that the direction never changes under power.
        self._forward = None
        for channel, _, _ in MOTORS:
            _power(channel, 0)
        if speed == 0:
            return
        if self._pins is None:
            self._pins = [gpio.open_pin(pin, gpio.OUTPUT) for _, pin, _ in MOTORS]
        hat.write(PRESCALER, 10 - 1)
        hat.write(PERIOD, STEPS)
        for pin, (_, _, forward) in zip(self._pins, MOTORS):
            gpio.put(pin, forward == (speed > 0))
        self._forward = speed > 0

    def _run(self, speed):
        if speed == 0 or self._forward != (speed > 0):
            self._set_direction(speed)
        if speed == 0:
            return
        for channel, _, _ in MOTORS:
            _power(channel, 50 + abs(speed) / 2)  # below half power they stall
