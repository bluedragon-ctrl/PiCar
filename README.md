# PiCar

Control application for the SunFounder PiCar-X on a Raspberry Pi. You drive from
a web page on your phone or computer.

**Current state:** the app installed on the Pi drives the real car. It is tested with
the wheels off the ground, but has not driven on the ground yet. Started by hand, the
app only simulates driving and writes the commands to the log. The camera, its pan and
tilt servos, the microphone, and the distance and grayscale sensors are real on the Pi. The app needs just
Python 3.9+, with no packages to install.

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
ssh -t picar 'git -C ~/PiCar pull --ff-only && ~/PiCar/deploy/install.sh'
```

The pull comes first because a running `install.sh` does not notice changes to itself.

To switch to another branch, add its name after `install.sh`. The script installs
a systemd service that starts at boot, and it fails unless the new version answers.

Follow the log:

```bash
ssh -t picar 'sudo journalctl -u picar -f'
```

The page has no password, so anyone on your network can drive the car, watch the
camera and listen to the microphone. Do not open the port to the internet.

## Speech

The Speech tab says a text in Czech or English. It works offline with Piper, which
comes with SunFounder's `robot-hat` library. Download the two voices once (126 MB):

```bash
ssh picar 'mkdir -p ~/.piper_models && cd ~/.piper_models && python3 -m piper_tts.download_voices cs_CZ-jirka-medium en_US-ryan-medium'
```

To use other [Piper voices](https://huggingface.co/rhasspy/piper-voices), download
them in the same way and change `VOICES` in `picar/speech.py`.

## Distance beep and microphone

While you drive forward, your phone or computer beeps if something is 25 cm ahead or
closer: slowly at first, faster from 18 cm, and without pauses from 10 cm. Change the
steps in `WARNINGS` in `picar/index.html`. It only warns: **the car does not stop by
itself**. The sensor can miss soft or slanted things, and it does not look back.

"Listen to the microphone" plays the sound around the car. It switches off when you
leave the page. Every open page shows "Microphone on" while anyone listens.

## Layout

| Path | Purpose |
| --- | --- |
| `picar/hatcar.py` | The real car: steering servo and motors |
| `picar/car.py` | Simulated car, speed limits, and the automatic stop |
| `picar/server.py`, `picar/index.html` | JSON API and control page |
| `picar/camera.py` | Camera pictures from `rpicam-vid`, which runs only while someone watches |
| `picar/mount.py` | Pan and tilt servos of the camera, with their limits |
| `picar/sensors.py` | Ultrasonic distance and the three grayscale sensors |
| `picar/gpio.py` | Pins of the Raspberry Pi |
| `picar/hat.py` | I2C messages to the Robot HAT |
| `picar/diagnostics.py` | Temperature, memory, power and battery for the Diagnostics tab |
| `picar/speech.py` | Speech in Czech and English through the HAT speaker |
| `picar/microphone.py` | Live sound from `arecord`, which runs only while someone listens |
| `deploy/install.sh` | Install and update on the Pi |

The arrows ↰ and ↱ on the page turn the wheels by 10° and leave them there, also
after the car stops. The button ⌖ below them centers the wheels again.

The car stops by itself if no command arrives for one second, for example when
Wi-Fi drops. The camera servos hold their last position. They do not move when the
app starts, only when someone uses the controls.

## Steering and motors

`--car` chooses what the drive buttons control:

| Value | Steering | Motors |
| --- | --- | --- |
| `simulated` (default) | no | no |
| `steering` | yes | always off |
| `real` | yes | yes, **the car drives** |

`deploy/install.sh` uses `real`, so the buttons on the installed page drive the car.

After changes, test with the wheels off the ground: `steering` first, then `real` at
the lowest speed. Set `STEERING_CENTER` in `picar/hatcar.py` if the wheels do not
point straight ahead, and the last value in `MOTORS` if a wheel turns the wrong way.

The motors need the HAT battery. They keep their last speed if the whole Pi
freezes, because the HAT drives them: then switch the HAT off. If only the app is
killed, they stop when the service starts again, a few seconds later.
