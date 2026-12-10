"""
Full remote control: live screen + mouse + keyboard + scroll.

    pip install Flask pyautogui numpy opencv-python pillow mss
    python "remote-access (mouse+keyboard).py"          # port 5000

Open the link printed in the console (it contains the access token).
Click the screen image once, then type to send keys.
Options: --port, --host 127.0.0.1, --scale 0.5, --fps 10, --no-auth  (see --help)
"""
from remote_core import run

if __name__ == "__main__":
    run("Remote Control (mouse + keyboard)", port=5000, mouse=True, keyboard=True)
