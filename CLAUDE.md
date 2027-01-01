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
  Deploy by merging to `main`, then `ssh -t picar '~/PiCar/deploy/install.sh'`.
- While the Pi runs on USB-C power, keep the Robot HAT switched off unless its
  manual allows both supplies at once.

## Hardware status

| Part | Status |
| --- | --- |
| USB microphone | Detected as ALSA card `Device`; recording not confirmed |
| Speaker | No output listed yet, only HDMI; needs the setup below |
| Robot HAT | Version and mounting not confirmed |
| Motors, servos, sensors, camera | Not installed |

OS version and exact kit (PiCar-X assumed) are not confirmed either.

## Audio

Test the microphone on the Pi. Use the card name, since numbers can change:

```bash
arecord -D plughw:CARD=Device,DEV=0 -f S16_LE -r 44100 -c 1 -d 5 ~/test.wav
```

The Robot HAT speaker needs SunFounder's library, branch `2.5.x`. Its installer
changes system settings and deletes any existing `robot-hat` and
`sunfounder-voice-assistant` folders in the home directory it uses:

```bash
curl -fsSL https://raw.githubusercontent.com/sunfounder/robot-hat/2.5.x/install.sh -o ~/robot-hat-install.sh
sudo bash ~/robot-hat-install.sh
```

Restart, then run `sudo robot_hat speaker setup` (sets the volume to 100% and can
play a loud sound), `robot_hat speaker test` and `robot_hat doctor`. Finish with
`robot_hat speaker disable`: the speaker can heat up while on but silent.

## Next steps

1. Test the microphone and speaker.
2. Emergency stop, speed limit and safe shutdown on the page; tests on GitHub.
3. Car class for the real hardware (see "When the hardware arrives" in the README).
