# PiCar: notes for Claude sessions

Read `README.md` first for running, testing and deploying.

## Rules

- This repository is public. Never commit passwords, keys, addresses or host names.
- Ask before anything that can move the motors or servos. Wheels off the ground.
- If `sudo` asks for a password, have the user run the command themselves.
- The app uses only the Python standard library. Keep it that way unless the
  hardware needs more.

## Setup

- The Pi is a Raspberry Pi 5, reached with `ssh picar` (an entry in the user's own
  `~/.ssh/config`). The user's computer runs Windows, so give PowerShell commands.
- The app is installed on the Pi as the `picar` systemd service, on port 8000.
  Deploy by merging to `main`, then
  `ssh -t picar 'git -C ~/PiCar pull --ff-only && ~/PiCar/deploy/install.sh'`.
- The Pi runs on USB-C power. SunFounder's V4 FAQ allows the HAT battery at the
  same time (anti-backflow diode), and the speaker test ran that way without power
  warnings. Otherwise keep the HAT switched off.

## Hardware status

| Part | Status |
| --- | --- |
| USB microphone | Works: ALSA card `Device`, clear recording |
| Speaker | Works: on the HAT, ALSA card `sndrpihifiberry`, volume 100% |
| Robot HAT | V4, mounted; `robot_hat doctor` passes all checks |
| Camera | Works: OV5647, 640x480 at 15 pictures per second |
| Camera servos | Work: pan on P0, tilt on P1, no calibration set, tested to 20° each way |
| Ultrasonic sensor | Works: trigger on D2 (GPIO27), echo on D3 (GPIO22) |
| Grayscale sensor | Gives steady values on A0 to A2; left/right order and black/white not checked |
| Steering servo | Works: on P2, no calibration needed, tested to 30° each way |
| Motors | Work: left P13 + D4, right P12 + D5, both directions, tested only off the ground. Full driving is allowed on the installed page, but ask before you move the car yourself |

Kit: PiCar-X. The Pi is a 4 GB model with 64-bit Debian 13 (trixie).

## Audio

SunFounder's `robot-hat` library 2.5.8 is installed (branch `2.5.x`), and its
installer has already set up the sound card. Do not rerun it without asking: it
changes system settings and deletes the `robot-hat` and `sunfounder-voice-assistant`
folders in the home directory. Run it with the normal umask (022), or the library
is unreadable without `sudo`.

Record on the Pi. Use the card name, since numbers can change:

```bash
arecord -D plughw:CARD=Device,DEV=0 -f S16_LE -r 44100 -c 1 -d 5 ~/test.wav
```

Play through PipeWire. `aplay` can fail with "Device or resource busy", because
PipeWire may hold the card. Warn the user before any sound, and always switch the
amplifier off afterwards: the speaker can heat up while on but silent.

```bash
robot_hat speaker enable
pw-play /usr/share/sounds/alsa/Front_Center.wav
robot_hat speaker disable
```

## Speech

`POST /api/say` (`picar/speech.py`) makes sound: warn the user first. It needs the HAT
switched on. Piper makes a WAV file in about 1 s, `pw-play` plays it, and the amplifier
(GPIO20) is on only while playing. Both voices are installed in `~/.piper_models`.

## Camera

Only one program can use the camera at a time. The app holds it while the Drive tab
is open and for 5 seconds after, so close the page before running `rpicam-*` tools.

## Microphone

Only one program can record at a time. The app holds the microphone while a page has
"Listen" on (`POST /api/listen`, 16 kHz raw sound), so switch it off before `arecord`.
Recording in the room needs the user's agreement.

## Motors and servos

The installed service runs with `--car real`: `POST /api/drive` and `/api/steer` on
port 8000 move the car. For tests, run a copy on another port without `--car`.
`POST /api/look` on the Pi moves real servos, and so do the sliders and W A S D on
the page: ask first. They need the HAT switched on. Tests use a fake `hat.exchange`.

## Sensors

`GET /api/sensors` moves nothing. `distance` is null if the sensor does not answer,
and `distance.cm` is null if nothing is in range. `grayscale_history` holds the last
10 seconds in steps of 0.1 s, newest first, and is recorded only while a page asks. The ping uses the Linux GPIO device
directly (`picar/gpio.py`), so it needs no library.

The distance beep is made by the page (`WARNINGS` in `index.html`), not by the car.

## Next steps

1. Emergency stop, speed limit and safe shutdown on the page; tests on GitHub.
2. First drive on the ground.
