"""Health readings of the Raspberry Pi and the Robot HAT.

A reading that is not available (for example on a PC) is None.
"""

import glob
import os
import shutil
import subprocess
import threading
import time

HAT_ADDRESS = 0x14
HAT_BATTERY = 0x13  # ADC channel A4, behind a 1:3 voltage divider
I2C_SLAVE = 0x0703  # ioctl that selects the device address


def _read(path):
    with open(path) as file:
        return file.read()


def _temperature():
    return round(int(_read("/sys/class/thermal/thermal_zone0/temp")) / 1000, 1)


def _cpu_times():
    times = [int(n) for n in _read("/proc/stat").splitlines()[0].split()[1:9]]
    return sum(times), times[3] + times[4]  # total, idle + waiting for disk


def _cpu_percent():
    total, idle = _cpu_times()
    time.sleep(0.2)
    total2, idle2 = _cpu_times()
    return round(100 * (1 - (idle2 - idle) / (total2 - total)))


def _cpu_mhz():
    path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq"
    return int(_read(path)) // 1000


def _load():
    return float(_read("/proc/loadavg").split()[0])


def _memory():
    lines = (line.split() for line in _read("/proc/meminfo").splitlines())
    kib = {line[0]: int(line[1]) for line in lines}
    total = kib["MemTotal:"]
    return {"used_mb": (total - kib["MemAvailable:"]) // 1024, "total_mb": total // 1024}


def _disk():
    usage = shutil.disk_usage(os.path.abspath(os.sep))
    return {"free_gb": round(usage.free / 1e9, 1), "total_gb": round(usage.total / 1e9, 1)}


def _fan_rpm():
    return int(_read(glob.glob("/sys/devices/platform/cooling_fan/hwmon/*/fan1_input")[0]))


def _wifi_dbm():
    return round(float(_read("/proc/net/wireless").splitlines()[2].split()[3]))


def _uptime():
    return int(float(_read("/proc/uptime").split()[0]))


def _vcgencmd(*args):
    result = subprocess.run(
        ["vcgencmd", *args], capture_output=True, text=True, timeout=2, check=True
    )
    return result.stdout.strip().split("=")[1]


def _power():
    """Firmware flags: the low bits are now, the same bits + 16 since boot."""
    flags = int(_vcgencmd("get_throttled"), 16)
    return {
        "undervoltage": bool(flags & 1),
        "slowed": bool(flags & 0b1110),
        "undervoltage_since_boot": bool(flags >> 16 & 1),
        "slowed_since_boot": bool(flags >> 16 & 0b1110),
    }


def _supply_volts():
    return round(float(_vcgencmd("pmic_read_adc", "EXT5V_V").rstrip("V")), 2)


def _battery_volts():
    """Same exchange as `get_battery_voltage` in SunFounder's robot-hat."""
    import fcntl  # not on Windows

    bus = os.open("/dev/i2c-1", os.O_RDWR)
    try:
        fcntl.ioctl(bus, I2C_SLAVE, HAT_ADDRESS)
        os.write(bus, bytes([HAT_BATTERY, 0, 0]))
        value = os.read(bus, 1)[0] << 8 | os.read(bus, 1)[0]
    finally:
        os.close(bus)
    if value > 4095:
        raise ValueError("not a 12-bit value")
    return round(value * 3.3 / 4095 * 3, 2)


READINGS = {
    "temperature_c": _temperature,
    "cpu_percent": _cpu_percent,
    "cpu_mhz": _cpu_mhz,
    "load": _load,
    "memory": _memory,
    "disk": _disk,
    "fan_rpm": _fan_rpm,
    "power": _power,
    "supply_volts": _supply_volts,
    "battery_volts": _battery_volts,
    "wifi_dbm": _wifi_dbm,
    "uptime_s": _uptime,
}


def _try(reading):
    try:
        return reading()
    except (OSError, ValueError, LookupError, ArithmeticError, ImportError,
            subprocess.SubprocessError):
        return None


class Diagnostics:
    """Shares one set of readings between all open pages for `max_age` seconds."""

    def __init__(self, max_age=1.0):
        self.max_age = max_age
        self._lock = threading.Lock()
        self._values = None
        self._time = 0.0

    def read(self):
        with self._lock:
            if self._values is None or time.monotonic() - self._time > self.max_age:
                self._values = {name: _try(r) for name, r in READINGS.items()}
                self._time = time.monotonic()
            return self._values
