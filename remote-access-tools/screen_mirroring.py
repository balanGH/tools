"""
View-only screen sharing with screenshot download and screen recording (.mp4).

    pip install Flask pyautogui numpy opencv-python pillow mss
    python screen_mirroring.py                           # port 8000

Open the link printed in the console (it contains the access token).
Recordings are saved in ./recordings/ and offered for download when stopped.
Options: --port, --host 127.0.0.1, --scale 0.5, --fps 10, --record-dir, --no-auth
"""
from remote_core import run

if __name__ == "__main__":
    run("Screen Mirroring", port=8000, record=True)
