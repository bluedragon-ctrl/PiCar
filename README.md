# PiCar

Control application for the SunFounder PiCar-X on a Raspberry Pi. You drive from
a web page on your phone or computer.

**Current state:** preparation. Driving is simulated: commands are only written
to the log. The camera, its pan and tilt servos, and the distance and grayscale
sensors are real when the app runs on the Pi. The app needs just Python 3.9+,
with no packages to install.

## Run it on any computer

```bash
python3 -m picar
```

Then open <http://127.0.0.1:8000>. Run the tests with:

```bash
python3 -m unittest discover tests
```

## Deploy to the Raspberry Pi

GitHub holds the code, and the Pi pulls it from there. Commit and push first.

The commands below run on your computer. They use the name `picar`, which you
define once in `~/.ssh/config` there (keep these details out of this public repo):

```
Host picar
    HostName <address of the Pi>
    User <your user on the Pi>
```

`-t` lets `sudo` ask for a password.

First time (the Pi needs `git`; add `-b <branch>` after `clone` for a branch
other than the default one):

```bash
ssh -t picar 'git clone https://github.com/bluedragon-ctrl/PiCar.git ~/PiCar && ~/PiCar/deploy/install.sh'
```

Every update:

```bash
ssh -t picar '~/PiCar/deploy/install.sh'
```

To switch to another branch, add its name after `install.sh`. The script installs
a systemd service that starts at boot, and it fails unless the new version answers.

Follow the log:

```bash
ssh -t picar 'sudo journalctl -u picar -f'
```

The page has no password, so anyone on your network can drive the car and watch
the camera. Do not open the port to the internet.

## Layout

| Path | Purpose |
| --- | --- |
| `picar/car.py` | Simulated car, speed limits, and the automatic stop |
| `picar/server.py`, `picar/index.html` | JSON API and control page |
| `picar/camera.py` | Camera pictures from `rpicam-vid`, which runs only while someone watches |
| `picar/mount.py` | Pan and tilt servos of the camera, with their limits |
| `picar/sensors.py` | Ultrasonic distance and the three grayscale sensors |
| `picar/hat.py` | I2C messages to the Robot HAT |
| `picar/diagnostics.py` | Temperature, memory, power and battery for the Diagnostics tab |
| `deploy/install.sh` | Install and update on the Pi |

The car stops by itself if no command arrives for one second, for example when
Wi-Fi drops. The camera servos hold their last position. They do not move when the
app starts, only when someone uses the controls.

## When the hardware arrives

1. Install SunFounder's [robot-hat](https://github.com/sunfounder/robot-hat) and
   [picar-x](https://github.com/sunfounder/picar-x) libraries on the Pi, and
   calibrate with their tools.
2. `Picarx()` resets the HAT and also centers the camera servos, which
   `picar/mount.py` drives. Only one of them should control these servos.
3. Add a car class with the methods of `SimulatedCar`, built on `picarx.Picarx`,
   and choose it in `picar/__main__.py`. Test first with the wheels off the ground.

Known trap: `Picarx()` (v2.0) calls `os.getlogin()`, which fails in a systemd
service because there is no login terminal. The car class has to work around it.
