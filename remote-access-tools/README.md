# 🖥️ Remote Access Tools

View and control this PC's screen from a browser on another device on the same network.

| Script | What it does | Port |
|--------|--------------|------|
| `remote-access (mouse+keyboard).py` | live screen + mouse + keyboard + scroll | 5000 |
| `remote-mouse_control.py` | live screen + mouse + scroll | 5000 |
| `screen_mirroring.py` | view only, plus screenshot and recording (.mp4) | 8000 |

All three use the shared code in `remote_core.py`.

## Setup

```bash
pip install Flask pyautogui numpy opencv-python pillow mss
```

`mss` is optional, but it captures the screen several times faster than pyautogui.
On Linux, pyautogui may also need `sudo apt-get install scrot python3-tk python3-dev python3-xlib`.
On macOS, allow Screen Recording and Accessibility for your terminal.

## Usage

```bash
python "remote-access (mouse+keyboard).py"
```

The console prints a link like this one:

```
  this PC : http://localhost:5000/?token=s3-T2UXhTYpg5aPjXbvg_w
  LAN     : http://192.168.1.20:5000/?token=s3-T2UXhTYpg5aPjXbvg_w
```

Open the **LAN** link on the other device. Without the token, the page returns *Access denied*. The token changes on every start, unless you set one with `--token`.

- **Mouse:** move, click, drag, right-click and the scroll wheel all work. Untick **Control** to just watch.
- **Phone / tablet:** tap to left-click, long-press to right-click, drag one finger to move the cursor, and swipe two fingers to scroll. Untick **Control** to scroll or zoom the page itself.
- **Phone keyboard:** tap **⌨ Keyboard** to open the on-screen keyboard. Typing, backspace, Enter and autocorrect all reach the PC. Only English (ASCII) characters can be typed; emoji and other scripts are skipped.
- **Keyboard:** click the screen image once (it gets a green outline), then type. Keys held down are released if you switch away from the page.
- **Fit to window / Fullscreen:** show the whole screen without scrolling.
- **Screenshot / recording** (`screen_mirroring.py`): recordings are saved in `./recordings/` and download when you stop recording.

### Options (all scripts)

| Option | Meaning |
|--------|---------|
| `--port 6000` | different port |
| `--host 127.0.0.1` | this PC only (default `0.0.0.0` = whole LAN) |
| `--scale 0.5` | send a smaller picture, for slow Wi-Fi (clicks still land correctly) |
| `--fps 10` / `--quality 50` | lower frame rate / JPEG quality, for less bandwidth |
| `--token mysecret` | fixed token instead of a random one |
| `--no-auth` | no token: **anyone on the network gets control** |
| `--record-dir path` | where recordings go |

## 🔐 Security

- Treat the token link like a password: anyone who has it can control the PC while the script runs.
- Traffic is plain HTTP, so someone on the same network could see the screen stream and the token. Use only on networks you trust, and never forward the port to the internet.
- Stop the script (Ctrl+C) when you're done.
- The pyautogui fail-safe (moving the mouse into a corner to abort) is turned off, because remote moves into a corner would trigger it. Stop with Ctrl+C instead.

## ❓ Troubleshooting

- **Black or frozen image:** grant screen capture permission (macOS / Wayland), or the screen may be locked.
- **Can't reach it from the phone:** check both devices are on the same network, and allow Python through the firewall (Windows asks on first run). If several addresses are printed, use the one in the same range as the phone, usually your Wi-Fi's `192.168.x.x`. VPN (`10.x`) and WSL/Hyper-V (`172.x`) adapters can't be reached from other devices. Run `ipconfig` and check your Wi-Fi adapter's IPv4 address.
- **Keys don't work:** click the screen image first. Keys pressed elsewhere on the page aren't sent.
- Only the primary monitor is shared.
