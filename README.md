# 🛠️ Tools

A collection of utilities for media compression, remote access, and media downloading built with Python and C++.

---

## 📁 Project Structure

```plaintext
tools/
├── document-tools/                 # offline PDF tools (new)
│   ├── pdf_tools.py                # merge, reorder, split, compress, PDF<->images, ...
│   ├── requirements.txt
│   └── README.md
├── media-tools/
│   ├── compression/
│   │   ├── image_compression.cpp
│   │   ├── image_resize_compress.py  # target KB, exact size, presets (new)
│   │   ├── video_compression.cpp
│   │   ├── video_compression.py
│   │   ├── VideoCompressing.py
│   │   └── README.md
│   └── downloader/
│       ├── youtube_mp4_to_mp3.py
│       ├── yt_download_(vid+aud).py
│       └── README.md
├── local_chat/
│   ├── server.py
│   └── client.html
└── remote-access-tools/
    ├── remote-access (mouse+keyboard).py
    ├── remote-mouse_control.py
    ├── screen_mirroring.py
    └── README.md
```

---

## 📄 Offline PDF Tools (`document-tools/pdf_tools.py`)

Requires `pip install pypdf pillow pymupdf` (pymupdf only for PDF → images). Run `python pdf_tools.py` for an interactive menu, or:

```bash
python pdf_tools.py merge a.pdf b.pdf -o merged.pdf
python pdf_tools.py reorder in.pdf "3,1,2,4-end"
python pdf_tools.py extract in.pdf "2,5-7"
python pdf_tools.py delete in.pdf "1,10-12"
python pdf_tools.py rotate in.pdf 90 --pages 1-3
python pdf_tools.py split in.pdf --ranges 1-3 4-end
python pdf_tools.py images2pdf scan1.jpg scan2.jpg -o scans.pdf --page-size a4
python pdf_tools.py compress in.pdf --level high       # or --max-kb 500
python pdf_tools.py pdf2images in.pdf --dpi 200 -f jpg
```

See [document-tools/README.md](document-tools/README.md) for all options.

---

## 🖼️ Compression Tools

### Image Compression (C++ with libjpeg)

* Compile with:

  ```bash
  g++ image_compression.cpp -o image_compression -ljpeg
  ```

* Run:

  ```bash
  ./image_compression input.jpg output.jpg 75
  ```

  Where `75` is quality (0-100).

---

### Image Resize & Compress to a Target Size (Python + Pillow)

```bash
python image_resize_compress.py photo.jpg --max-kb 100                         # under 100 KB
python image_resize_compress.py photo.jpg --size 600x600 --fit cover --max-kb 50
python image_resize_compress.py photo.jpg --preset passport                    # 35x45 mm @300 dpi
python image_resize_compress.py ./photos -d ./out --width 1920 -f webp         # batch
```

See [media-tools/compression/README.md](media-tools/compression/README.md) for fit modes and presets.

---

### Video Compression (Python with FFmpeg/OpenCV)

* Run the Python script:

  ```bash
  python3 video_compression.py
  ```

* Follow prompts to compress video by selecting bitrate, resolution, etc.

---

## 📥 Downloader Tools

### 1. `youtube_mp4_to_mp3.py`

* Convert YouTube videos (mp4) to mp3 audio.

* Usage:

  ```bash
  python youtube_mp4_to_mp3.py
  ```

### 2. `yt_download_(vid+aud).py`

* Download YouTube video and audio streams separately.

* Usage:

  ```bash
  python yt_download_(vid+aud).py
  ```

---

## 🖥️ Remote Access Tools

View and control this PC from a browser on another device on the LAN. Each script prints a link with a random **access token**; only that link works.

```bash
pip install Flask pyautogui numpy opencv-python pillow mss
python "remote-access (mouse+keyboard).py"   # screen + mouse + keyboard   (port 5000)
python remote-mouse_control.py               # screen + mouse              (port 5000)
python screen_mirroring.py                   # view + screenshot + .mp4    (port 8000)
```

See [remote-access-tools/README.md](remote-access-tools/README.md) for the options (`--scale`, `--fps`, `--host`, ...).

---

## 💬 Local Chat

```bash
pip install "websockets>=13"
python local_chat/server.py        # then open http://<pc-ip>:8080 on each device
```

See [local_chat/README.md](local_chat/README.md).

---

## 🚀 Getting Started

### Clone Repo

```bash
git clone https://github.com/balanGH/tools.git
cd tools
```

### Install Dependencies

* For image compression:

  ```bash
  sudo apt-get install libjpeg-dev
  ```

* For video compression:

  ```bash
  pip install moviepy opencv-python ffmpeg-python
  ```

* For downloader tools:

  * Usually requires `pytube` or similar (check downloader scripts).

  ```bash
  pip install pytube
  ```

* For remote access tools:

  ```bash
  pip install Flask pyautogui numpy opencv-python pillow mss
  ```

* Additional Linux dependencies for pyautogui:

  ```bash
  sudo apt-get install scrot python3-tk python3-dev python3-xlib
  ```

---

## 🔐 Security Notes

* Servers listen on `0.0.0.0`, so they're reachable on the local network. Use `--host 127.0.0.1` to limit them to this PC.
* Remote access tools require the per-run token link. Treat it like a password. Traffic is plain HTTP, so use them only on trusted networks.
* Local chat has no encryption or accounts. It's meant for trusted LANs.

---

## ❓ Troubleshooting

* Mouse/keyboard control requires browser focus.
* Screen capture may require system permissions.
* Recordings are saved in `./recordings/` as `.mp4`.
* Downloader scripts may need updated libraries or API keys.

---

## 📄 License

For educational and personal use. Modify and distribute responsibly.

---

## 👨‍💻 Author

Created with ❤️ by **balanGH**
