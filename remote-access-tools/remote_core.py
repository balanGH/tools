"""
Shared code for the remote access tools (screen stream, mouse, keyboard,
screenshot, recording). The three scripts in this folder are thin wrappers.

    pip install Flask pyautogui numpy opencv-python pillow mss
    (mss is optional but captures the screen much faster)

Every server prints a link containing a random access token. Only browsers
that opened that link can view or control the screen.
"""

import argparse
import hmac
import io
import json
import os
import secrets
import socket
import sys
import threading
import time
from datetime import datetime

import cv2
import numpy as np
import pyautogui
from flask import Flask, Response, jsonify, request, send_file

try:
    import mss
except ImportError:
    mss = None

pyautogui.PAUSE = 0          # default adds 0.1 s after every call -> laggy remote input
pyautogui.FAILSAFE = False   # remote moves into a corner must not raise; stop with Ctrl+C

COOKIE = "remote_token"

# browser KeyboardEvent.key -> pyautogui key name
KEY_MAP = {
    "Enter": "enter", "Backspace": "backspace", "Tab": "tab", "Escape": "esc",
    " ": "space", "Delete": "delete", "Insert": "insert", "Home": "home", "End": "end",
    "PageUp": "pageup", "PageDown": "pagedown",
    "ArrowLeft": "left", "ArrowRight": "right", "ArrowUp": "up", "ArrowDown": "down",
    "Control": "ctrl", "Shift": "shift", "Alt": "alt", "AltGraph": "altright",
    "Meta": "command" if sys.platform == "darwin" else "win",
    "CapsLock": "capslock", "NumLock": "numlock", "ScrollLock": "scrolllock",
    "ContextMenu": "apps", "PrintScreen": "printscreen", "Pause": "pause",
    "AudioVolumeMute": "volumemute", "AudioVolumeUp": "volumeup",
    "AudioVolumeDown": "volumedown",
    **{f"F{i}": f"f{i}" for i in range(1, 25)},
}
BUTTONS = {0: "left", 1: "middle", 2: "right"}


def lan_ips():
    """This PC's IPv4 addresses, most likely Wi-Fi / Ethernet first.

    VPNs (often 10.x) and virtual adapters (WSL / Hyper-V, often 172.x) can own
    the default route, so home-network ranges (192.168.x) are ranked first.
    """
    ips = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))          # UDP: no packet is sent
        ips.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    ips = [ip for ip in ips if not ip.startswith(("127.", "169.254."))]

    def rank(ip):
        a, b = (int(x) for x in ip.split(".")[:2])
        if a == 192 and b == 168:
            return 0
        if a == 10:
            return 1
        if a == 172 and 16 <= b <= 31:
            return 2
        return 3

    ips.sort(key=rank)                      # stable: default-route order kept within a rank
    return ips or ["127.0.0.1"]


# ---------------------------------------------------------------- capture

class ScreenCapture:
    """Captures the primary screen in a background thread, only while needed."""

    def __init__(self, fps=15, quality=70, scale=1.0):
        self.fps, self.quality, self.scale = fps, quality, scale
        self.cond = threading.Condition()
        self.jpeg = None            # latest stream frame (possibly scaled)
        self.frame = None           # latest full-resolution BGR frame
        self.seq = 0
        self.viewers = 0
        self.writer = None          # cv2.VideoWriter while recording
        self.record_path = None
        self.record_started = 0.0
        self.frames_written = 0
        self.rec_lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def _grabber(self):
        if mss is not None:
            sct = mss.mss()                       # must be created in this thread
            mon = sct.monitors[1]                 # primary monitor
            return lambda: cv2.cvtColor(np.asarray(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        return lambda: cv2.cvtColor(np.asarray(pyautogui.screenshot()), cv2.COLOR_RGB2BGR)

    def _loop(self):
        grab = self._grabber()
        interval = 1.0 / self.fps
        while True:
            if self.viewers <= 0 and self.writer is None:
                time.sleep(0.2)                   # nobody watching: stay idle
                continue
            start = time.time()
            try:
                frame = grab()
            except Exception as e:                # e.g. locked screen / no display
                print(f"[capture] {e}")
                time.sleep(1)
                continue

            small = frame
            if self.scale != 1.0:
                small = cv2.resize(frame, None, fx=self.scale, fy=self.scale,
                                   interpolation=cv2.INTER_AREA)
            ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
            with self.cond:
                self.frame = frame
                if ok:
                    self.jpeg = jpeg.tobytes()
                    self.seq += 1
                self.cond.notify_all()

            self._record(frame)
            time.sleep(max(0.0, interval - (time.time() - start)))

    # ---- streaming

    def stream(self):
        with self.cond:
            self.viewers += 1
        try:
            last = 0                              # seq 0 = no frame captured yet
            while True:
                with self.cond:
                    self.cond.wait_for(lambda: self.seq != last, timeout=5)
                    if self.seq == last:
                        continue
                    last, jpeg = self.seq, self.jpeg
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n"
                       b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                       + jpeg + b"\r\n")
        finally:                                  # browser closed the stream
            with self.cond:
                self.viewers -= 1

    def screenshot_jpeg(self):
        with self.cond:
            if self.frame is None:
                self.viewers += 1                 # wake the loop for one frame
                self.cond.wait_for(lambda: self.frame is not None, timeout=5)
                self.viewers -= 1
            frame = self.frame
        if frame is None:
            return None
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        return jpeg.tobytes() if ok else None

    # ---- recording

    def start_recording(self, folder):
        with self.rec_lock:
            if self.writer is not None:
                return False, "Already recording"
            os.makedirs(folder, exist_ok=True)
            self.record_path = os.path.join(
                folder, datetime.now().strftime("recording_%Y%m%d_%H%M%S.mp4"))
            self.record_started = time.time()
            self.frames_written = 0
            self.writer = "pending"               # opened on first frame (size known)
            return True, os.path.basename(self.record_path)

    def stop_recording(self):
        with self.rec_lock:
            if self.writer is None:
                return False, "Not recording"
            if self.writer != "pending":
                self.writer.release()
            self.writer = None
            duration = time.time() - self.record_started
            return True, f"{duration:.1f}s, {self.frames_written} frames"

    def _record(self, frame):
        with self.rec_lock:
            if self.writer is None:
                return
            if self.writer == "pending":
                h, w = frame.shape[:2]            # real frame size, not pyautogui.size()
                self.writer = cv2.VideoWriter(self.record_path,
                                              cv2.VideoWriter_fourcc(*"mp4v"),
                                              self.fps, (w, h))
                if not self.writer.isOpened():
                    print("[record] could not open video writer")
                    self.writer = None
                    return
            # capture may run slower than fps: repeat frames so playback speed is real time
            due = int((time.time() - self.record_started) * self.fps) + 1
            for _ in range(max(1, due - self.frames_written)):
                self.writer.write(frame)
                self.frames_written += 1


# ---------------------------------------------------------------- page

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  body { margin: 0; background: #111; color: #eee; font-family: Arial, sans-serif; }
  #bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
         padding: 6px 10px; background: #222; position: sticky; top: 0; z-index: 1; }
  #bar h1 { font-size: 15px; margin: 0 auto 0 0; }
  button, label { background: #333; color: #eee; border: 1px solid #444; border-radius: 5px;
                  padding: 5px 10px; font-size: 13px; cursor: pointer; }
  button.on { background: #c62828; border-color: #e53935; }
  #status { font-size: 12px; color: #aaa; }
  #wrap { text-align: center; }
  #screen { width: 100%; height: auto; display: block; margin: 0 auto;
            user-select: none; -webkit-user-drag: none; outline: none; }
  #screen.control { cursor: crosshair; touch-action: none; }  /* touches go to the PC */
  #screen:focus { box-shadow: 0 0 0 2px #4caf50; }
  .hidden { display: none !important; }
  /* invisible but focusable: focusing it opens the phone keyboard */
  #kb { position: fixed; left: 0; bottom: 0; width: 1px; height: 1px; opacity: 0;
        border: 0; padding: 0; font-size: 16px; }
</style>
</head>
<body>
<div id="bar">
  <h1>__TITLE__</h1>
  <label class="__MOUSE__"><input type="checkbox" id="ctl" checked> Control</label>
  <button id="kbBtn" class="__KBD__">⌨ Keyboard</button>
  <button id="fitBtn">Fit to window</button>
  <button id="fsBtn">Fullscreen</button>
  <button id="shotBtn" class="__SHOT__">Screenshot</button>
  <button id="recBtn" class="__REC__">Start recording</button>
  <span id="status"></span>
</div>
<input id="kb" class="__KBD__" autocomplete="off" autocapitalize="off" autocorrect="off"
       spellcheck="false" enterkeyhint="send" aria-label="type to the PC">
<div id="wrap"><img id="screen" alt="screen" tabindex="0" draggable="false"></div>
<script>
const MOUSE = __MOUSE_ON__, KEYS = __KEYS_ON__, TOKEN = __TOKEN__;
// the token goes with every request, so it works even if the browser drops cookies
const withToken = url => TOKEN ? url + '?token=' + encodeURIComponent(TOKEN) : url;
const img = document.getElementById('screen');
img.src = withToken('/video_feed');
const ctl = document.getElementById('ctl');
const status = document.getElementById('status');
const say = t => { status.textContent = t; };

function post(url, body) {
  return fetch(url, { method: 'POST',
                      headers: { 'Content-Type': 'application/json', 'X-Token': TOKEN },
                      body: JSON.stringify(body) })
    .then(r => r.json()).catch(() => ({ status: 'error', message: 'connection lost' }));
}

img.onerror = () => { say('Stream stopped - reload the page'); };

// ---- view
let fit = false;
document.getElementById('fitBtn').onclick = () => {
  fit = !fit;
  img.style.width = fit ? 'auto' : '100%';
  img.style.maxHeight = fit ? 'calc(100vh - 50px)' : '';
  img.style.maxWidth = '100%';
};
document.getElementById('fsBtn').onclick = () =>
  document.fullscreenElement ? document.exitFullscreen() : img.requestFullscreen();

// ---- mouse (coordinates sent as 0..1 of the image, so any scaling/DPI works)
function pos(e) {
  const r = img.getBoundingClientRect();
  return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
           y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
}
const controlling = () => MOUSE && ctl.checked;

if (MOUSE) {
  img.classList.add('control');
  ctl.onchange = () => img.classList.toggle('control', ctl.checked);
  let pending = null, timer = null;
  img.addEventListener('mousemove', e => {        // throttle moves to ~30/s
    if (!controlling()) return;
    pending = pos(e);
    if (!timer) timer = setTimeout(() => {
      timer = null; post('/mouse', { type: 'move', ...pending });
    }, 33);
  });
  img.addEventListener('mousedown', e => {
    if (!controlling()) return;
    e.preventDefault(); img.focus();
    post('/mouse', { type: 'down', button: e.button, ...pos(e) });
  });
  img.addEventListener('mouseup', e => {
    if (!controlling()) return;
    e.preventDefault();
    post('/mouse', { type: 'up', button: e.button, ...pos(e) });
  });
  img.addEventListener('contextmenu', e => { if (controlling()) e.preventDefault(); });
  img.addEventListener('dragstart', e => e.preventDefault());
  img.addEventListener('wheel', e => {
    if (!controlling()) return;
    e.preventDefault();
    post('/mouse', { type: 'scroll', dy: -Math.sign(e.deltaY) * 3,
                     dx: Math.sign(e.deltaX) * 3, ...pos(e) });
  }, { passive: false });

  // ---- touch (phones / tablets)
  //   tap = left click, long-press = right click,
  //   1-finger drag = move cursor, 2-finger swipe = scroll
  const STEP = 20;                 // px of finger travel per scroll step
  let t = null;                    // current gesture state
  const point = touch => pos({ clientX: touch.clientX, clientY: touch.clientY });
  const center = ts => ({ clientX: (ts[0].clientX + ts[1].clientX) / 2,
                          clientY: (ts[0].clientY + ts[1].clientY) / 2 });

  img.addEventListener('touchstart', e => {
    if (!controlling()) return;
    e.preventDefault();            // stop page scroll/zoom and fake mouse events
    if (e.touches.length === 1) {
      const p = e.touches[0];
      t = { mode: 'tap', x0: p.clientX, y0: p.clientY, at: point(p), done: false };
      t.timer = setTimeout(() => {               // long-press -> right click
        if (t && t.mode === 'tap') {
          t.done = true;
          post('/mouse', { type: 'click', button: 2, ...t.at });
          if (navigator.vibrate) navigator.vibrate(30);
        }
      }, 600);
    } else if (e.touches.length === 2) {
      if (t) clearTimeout(t.timer);
      const c = center(e.touches);
      t = { mode: 'scroll', lx: c.clientX, ly: c.clientY, ax: 0, ay: 0, at: pos(c), done: true };
    }
  }, { passive: false });

  img.addEventListener('touchmove', e => {
    if (!controlling() || !t) return;
    e.preventDefault();
    if (t.mode === 'scroll' && e.touches.length >= 2) {
      const c = center(e.touches);
      t.ay += c.clientY - t.ly; t.ax += t.lx - c.clientX;   // finger up -> scroll down
      t.lx = c.clientX; t.ly = c.clientY;
      const dy = Math.trunc(t.ay / STEP), dx = Math.trunc(t.ax / STEP);
      if (dy || dx) {
        t.ay -= dy * STEP; t.ax -= dx * STEP;
        post('/mouse', { type: 'scroll', dy, dx, ...t.at });
      }
    } else if (e.touches.length === 1) {
      const p = e.touches[0];
      if (t.mode === 'tap' && Math.hypot(p.clientX - t.x0, p.clientY - t.y0) > 10) {
        clearTimeout(t.timer);
        t.mode = 'move'; t.done = true;
      }
      if (t.mode === 'move') {                    // throttled cursor move
        t.next = point(p);
        if (!t.pending) {
          t.pending = true;
          setTimeout(() => { if (t) { t.pending = false; post('/mouse', { type: 'move', ...t.next }); } }, 33);
        }
      }
    }
  }, { passive: false });

  img.addEventListener('touchend', e => {
    if (!controlling() || !t) return;
    e.preventDefault();
    if (e.touches.length) return;                // wait until all fingers are up
    clearTimeout(t.timer);
    if (t.mode === 'tap' && !t.done) {
      img.focus();
      post('/mouse', { type: 'click', button: 0, ...t.at });
    }
    t = null;
  }, { passive: false });
  img.addEventListener('touchcancel', () => { if (t) clearTimeout(t.timer); t = null; });
}

// ---- keyboard: active while the screen image has focus (click it first)
if (KEYS) {
  const down = new Set();
  img.addEventListener('keydown', e => {
    if (!controlling()) return;
    e.preventDefault();
    down.add(e.key);
    post('/keyboard', { type: 'keydown', key: e.key });
  });
  img.addEventListener('keyup', e => {
    if (!controlling()) return;
    e.preventDefault();
    down.delete(e.key);
    post('/keyboard', { type: 'keyup', key: e.key });
  });
  // leaving the page while a key is held would leave it stuck on the remote PC
  const releaseAll = () => { if (down.size) { down.clear(); post('/keyboard', { type: 'release_all' }); } };
  img.addEventListener('blur', releaseAll);
  window.addEventListener('blur', releaseAll);
  img.addEventListener('focus', () => say('Keyboard active'));
  img.addEventListener('blur', () => say('Click the screen to type'));
  say('Click the screen to type');

  // ---- phone keyboard: a hidden text box opens the on-screen keyboard.
  // Mobile keyboards often report key "Unidentified", so instead of key events
  // we compare the box's text with what was sent and send the difference
  // (this also handles autocorrect and word suggestions).
  const kb = document.getElementById('kb');
  const SENTINEL = '  ';           // lets Backspace work when nothing is typed yet
  let last = SENTINEL, composing = false, queue = Promise.resolve();
  const sendKb = body => { queue = queue.then(() => post('/keyboard', body)); };  // keep order
  const resetKb = () => { kb.value = SENTINEL; last = SENTINEL; };
  document.getElementById('kbBtn').onclick = () => { resetKb(); kb.focus(); };
  kb.addEventListener('focus', () => say('Typing to PC - tap ⌨ again if it closes'));
  kb.addEventListener('blur', () => say(''));
  kb.addEventListener('compositionstart', () => { composing = true; });
  kb.addEventListener('compositionend', () => { composing = false; });
  kb.addEventListener('input', () => {
    const now = kb.value;
    let i = 0;
    while (i < last.length && i < now.length && last[i] === now[i]) i++;
    const removed = last.length - i, added = now.slice(i);
    if (removed) sendKb({ type: 'press', key: 'Backspace', count: removed });
    if (added) sendKb({ type: 'text', text: added });
    last = now;
    if (!now.startsWith(SENTINEL) || (!composing && now.length > 200)) resetKb();
  });
  const SPECIAL = ['Enter', 'Tab', 'Escape', 'ArrowLeft', 'ArrowRight', 'ArrowUp',
                   'ArrowDown', 'Delete', 'Home', 'End', 'PageUp', 'PageDown'];
  kb.addEventListener('keydown', e => {
    if (!SPECIAL.includes(e.key) || composing) return;
    e.preventDefault();
    sendKb({ type: 'press', key: e.key, count: 1 });
    if (e.key === 'Enter') resetKb();
  });
}

// ---- screenshot / recording
document.getElementById('shotBtn').onclick = () => { window.location.href = withToken('/screenshot'); };
const recBtn = document.getElementById('recBtn');
recBtn.onclick = async () => {
  const start = !recBtn.classList.contains('on');
  const d = await post('/record', { action: start ? 'start' : 'stop' });
  if (d.status !== 'ok') { say('Error: ' + d.message); return; }
  recBtn.classList.toggle('on', start);
  recBtn.textContent = start ? 'Stop recording' : 'Start recording';
  say(start ? 'Recording...' : 'Saved ' + d.message);
  if (!start) window.location.href = withToken('/download_video');
};
</script>
</body>
</html>"""


DENIED_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Access denied</title>
<style>
  body { background: #111; color: #eee; font-family: Arial, sans-serif; display: flex;
         justify-content: center; padding-top: 15vh; margin: 0; }
  form { background: #222; padding: 20px; border-radius: 10px; width: min(90vw, 360px); }
  input, button { width: 100%; padding: 10px; margin-top: 10px; border-radius: 6px;
                  border: 1px solid #444; font-size: 16px; box-sizing: border-box; }
  input { background: #333; color: #fff; }
  button { background: #4caf50; color: #fff; border: none; }
  small { color: #aaa; }
</style></head>
<body><form method="get" action="/">
  <h3>Access denied</h3>
  <small>Reason: __REASON__.<br>Enter the token shown in the server console
  (the part after <code>?token=</code>).</small>
  <input name="token" placeholder="token" autocomplete="off" autocapitalize="off"
         autocorrect="off" spellcheck="false" autofocus>
  <button type="submit">Open</button>
</form></body></html>"""


# ---------------------------------------------------------------- app

def create_app(title, mouse=False, keyboard=False, record=False, token=None,
               fps=15, quality=70, scale=1.0, record_dir="recordings"):
    app = Flask(__name__)
    cap = ScreenCapture(fps, quality, scale)
    input_lock = threading.Lock()                 # keep input events in order
    held_keys = set()

    def flag(on):
        return "" if on else "hidden"

    page = (PAGE.replace("__TITLE__", title)
            .replace("__MOUSE__", flag(mouse)).replace("__SHOT__", flag(record))
            .replace("__REC__", flag(record)).replace("__KBD__", flag(keyboard))
            .replace("__MOUSE_ON__", "true" if mouse else "false")
            .replace("__KEYS_ON__", "true" if keyboard else "false"))

    def ok(**kw):
        return jsonify(status="ok", **kw)

    def err(msg, code=400):
        return jsonify(status="error", message=msg), code

    def valid(value):
        return bool(value) and hmac.compare_digest(value.strip().encode(), token.encode())

    @app.before_request
    def check_token():
        if request.path == "/favicon.ico":
            return "", 204
        if not token:
            return None
        # URL (?token=), header (page's fetch calls) or cookie (set after first visit)
        for source in (request.args.get("token"), request.headers.get("X-Token"),
                       request.cookies.get(COOKIE)):
            if valid(source):
                return None
        supplied = request.args.get("token") or request.headers.get("X-Token")
        reason = ("wrong token - it changes every time the server starts"
                  if supplied else "no token")
        print(f"[auth] denied {request.remote_addr} {request.path}: {reason}")
        return DENIED_PAGE.replace("__REASON__", reason), 401

    @app.after_request
    def after(resp):
        resp.headers["Cache-Control"] = "no-store"
        if token and valid(request.args.get("token")) and request.path == "/":
            # remember the token so reloading without ?token= also works
            resp.set_cookie(COOKIE, token, httponly=True, samesite="Lax")
        return resp

    @app.route("/")
    def index():
        return page.replace("__TOKEN__", json.dumps(token or ""))

    @app.route("/video_feed")
    def video_feed():
        return Response(cap.stream(), mimetype="multipart/x-mixed-replace; boundary=frame")

    if mouse:
        @app.route("/mouse", methods=["POST"])
        def mouse_event():
            d = request.get_json(silent=True) or {}
            try:
                sw, sh = pyautogui.size()
                x = round(float(d.get("x", 0)) * (sw - 1))
                y = round(float(d.get("y", 0)) * (sh - 1))
            except (TypeError, ValueError):
                return err("bad coordinates")
            kind = d.get("type")
            button = BUTTONS.get(d.get("button", 0), "left")
            with input_lock:
                try:
                    if kind == "move":
                        pyautogui.moveTo(x, y)
                    elif kind == "down":
                        pyautogui.mouseDown(x, y, button=button)
                    elif kind == "up":
                        pyautogui.mouseUp(x, y, button=button)
                    elif kind == "click":
                        pyautogui.click(x, y, button=button)
                    elif kind == "scroll":
                        pyautogui.moveTo(x, y)
                        if d.get("dy"):
                            pyautogui.scroll(int(d["dy"]) * 40)
                        if d.get("dx"):
                            pyautogui.hscroll(int(d["dx"]) * 40)
                    else:
                        return err("unknown event type")
                except Exception as e:
                    return err(str(e), 500)
            return ok()

    if keyboard:
        @app.route("/keyboard", methods=["POST"])
        def keyboard_event():
            d = request.get_json(silent=True) or {}
            kind = d.get("type")
            with input_lock:
                if kind == "release_all":
                    for k in list(held_keys):
                        pyautogui.keyUp(k)
                    held_keys.clear()
                    return ok()
                if kind == "text":                   # typed on a phone keyboard
                    text = str(d.get("text", ""))[:1000]
                    # pyautogui can only type ASCII; others (emoji, Tamil...) are skipped
                    skipped = sorted({c for c in text if ord(c) > 126})
                    try:
                        for line_no, line in enumerate(text.split("\n")):
                            if line_no:
                                pyautogui.press("enter")
                            pyautogui.write(line)
                    except Exception as e:
                        return err(str(e), 500)
                    return ok(skipped="".join(skipped)) if skipped else ok()
                raw = d.get("key") or ""
                key = KEY_MAP.get(raw, raw if len(raw) == 1 else raw.lower())
                if key not in pyautogui.KEYBOARD_KEYS and len(key) == 1:
                    key = key.lower()               # 'A' with Shift held remotely -> 'a'
                if key not in pyautogui.KEYBOARD_KEYS:
                    return ok(ignored=raw)           # e.g. "Dead", "Unidentified"
                try:
                    if kind == "press":
                        count = max(1, min(int(d.get("count", 1)), 200))
                        pyautogui.press(key, presses=count)
                    elif kind == "keydown":
                        pyautogui.keyDown(key)
                        held_keys.add(key)
                    elif kind == "keyup":
                        pyautogui.keyUp(key)
                        held_keys.discard(key)
                    else:
                        return err("unknown keyboard event")
                except Exception as e:
                    return err(str(e), 500)
            return ok()

    if record:
        @app.route("/screenshot")
        def screenshot():
            data = cap.screenshot_jpeg()
            if data is None:
                return "No screenshot available yet.", 503
            name = datetime.now().strftime("screenshot_%Y%m%d_%H%M%S.jpg")
            return send_file(io.BytesIO(data), mimetype="image/jpeg",
                             as_attachment=True, download_name=name)

        @app.route("/record", methods=["POST"])
        def record_event():
            action = (request.get_json(silent=True) or {}).get("action")
            if action == "start":
                good, msg = cap.start_recording(os.path.abspath(record_dir))
            elif action == "stop":
                good, msg = cap.stop_recording()
            else:
                return err("unknown action")
            if good:
                print(f"[record] {action}: {msg}")
                return ok(message=msg)
            return err(msg, 409)

        @app.route("/download_video")
        def download_video():
            path = cap.record_path
            if not path or not os.path.exists(path):
                return "No recording yet.", 404
            if cap.writer is not None:
                return "Stop the recording first.", 409
            return send_file(path, as_attachment=True)

    return app


def run(title, port, mouse=False, keyboard=False, record=False):
    ap = argparse.ArgumentParser(description=title)
    ap.add_argument("--host", default="0.0.0.0",
                    help="0.0.0.0 = reachable on the LAN (default), 127.0.0.1 = this PC only")
    ap.add_argument("--port", type=int, default=port)
    ap.add_argument("--token", help="access token (default: random each start)")
    ap.add_argument("--no-auth", action="store_true",
                    help="disable the access token (anyone on the network gets access!)")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--quality", type=int, default=70, help="stream JPEG quality 1-100")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="stream scale, e.g. 0.5 for slow Wi-Fi (input still maps correctly)")
    ap.add_argument("--record-dir", default="recordings")
    a = ap.parse_args()

    token = None if a.no_auth else (a.token or secrets.token_urlsafe(16))
    app = create_app(title, mouse, keyboard, record, token,
                     a.fps, a.quality, a.scale, a.record_dir)

    q = f"/?token={token}" if token else "/"
    print(f"\n  {title}")
    print(f"  this PC : http://localhost:{a.port}{q}")
    if a.host != "127.0.0.1":
        ips = lan_ips()
        print(f"  LAN     : http://{ips[0]}:{a.port}{q}")
        for ip in ips[1:]:
            print(f"  also    : http://{ip}:{a.port}{q}   (other network adapter)")
    if not token:
        print("  WARNING : --no-auth: anyone on this network can open it")
    if mss is None:
        print("  tip     : pip install mss  for faster screen capture")
    print("  Ctrl+C to stop\n")
    app.run(host=a.host, port=a.port, threaded=True)
