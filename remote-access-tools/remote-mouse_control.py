"""
Live screen + remote mouse control (move, click, drag, right-click, scroll).

    pip install Flask pyautogui numpy opencv-python pillow mss
    python remote-mouse_control.py                       # port 5000

Open the link printed in the console (it contains the access token).
Options: --port, --host 127.0.0.1, --scale 0.5, --fps 10, --no-auth  (see --help)
"""
from remote_core import run

if __name__ == "__main__":
    run("Remote Mouse Control", port=5000, mouse=True)
