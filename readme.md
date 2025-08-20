Got it. Here’s a **drop-in README.md** for an **MVP** where the **Gemini CLI runs inside Nayak** (via a PTY wrapper) and **everything Gemini prints** is streamed to a **sample web page** (read-only viewer). I also included an optional toggle to mirror **human keystrokes** you type into the wrapper so the web viewer can see “what was sent” as well.

---

# Nayak – MVP (Gemini CLI → Web Read-Only Stream)

This MVP runs the **Gemini CLI** inside a **PTY wrapper** and mirrors its terminal output to a tiny **FastAPI hub**, which rebroadcasts lines to a **web page** over **WebSocket**.
Goal: **watch Gemini** from a browser, no control plane, no DB — just read-only streaming.

## Demo architecture

```
┌──────────────┐   stdout/stderr   ┌───────────────┐      WS       ┌──────────────┐
│ Gemini  CLI  │ ───────────────▶  │  Nayak Hub    │ ───────────▶  │  Web Viewer  │
│ (interactive)│   (PTY wrapper)   │  (FastAPI+WS) │               │ (HTML+JS)    │
└──────────────┘                   └───────────────┘               └──────────────┘
            ▲
    (optional mirror of what you type)
```

---

## 0) Prereqs

* Python 3.9+
* Node is **not** required.
* **Gemini CLI** installed & logged-in on the box where you’ll run the wrapper.

  * Example (varies by your environment):

    ```bash
    # one of these, depending on your setup
    brew install gemini
    # or
    npm i -g @google/gemini
    # then login
    gemini login
    ```

---

## 1) Project layout

```
nayak-mvp/
├─ hub/
│  ├─ server.py            # FastAPI hub: WS + /ingest
│  └─ requirements.txt
├─ wrapper/
│  └─ gemini_wrapper.py    # PTY wrapper around "gemini chat"
└─ web/
   └─ index.html           # single-file viewer (connects to WS)
```

---

## 2) Start the Hub (FastAPI, WebSocket)

**`hub/requirements.txt`**

```
fastapi==0.111.0
uvicorn[standard]==0.30.0
```

**`hub/server.py`**

```python
import json
import asyncio
from typing import Dict, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

app = FastAPI(title="Nayak Hub (MVP)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

# session_id -> set of websocket connections
CLIENTS: Dict[str, Set[WebSocket]] = {}
# optional: last N lines per session (to show some history on connect)
BUFFER: Dict[str, list] = {}

MAX_BUFFER = 500

@app.websocket("/ws/{session_id}")
async def ws(session: WebSocket, session_id: str):
    await session.accept()
    CLIENTS.setdefault(session_id, set()).add(session)

    # send a small backlog so the viewer isn't blank on join
    for item in BUFFER.get(session_id, []):
        try:
            await session.send_text(item)
        except Exception:
            pass

    try:
        while True:
            # we don't expect client -> server messages in read-only MVP
            await asyncio.sleep(60)
    except WebSocketDisconnect:
        pass
    finally:
        CLIENTS[session_id].discard(session)

@app.post("/ingest/{session_id}")
async def ingest(session_id: str, body: dict = Body(...)):
    """
    Body shape from wrapper:
      {"type":"stdout","line":"..."} or {"type":"stdin","line":"..."}
    We just fan out as-is to connected viewers.
    """
    msg = json.dumps(body, ensure_ascii=False)
    # buffer
    buf = BUFFER.setdefault(session_id, [])
    buf.append(msg)
    if len(buf) > MAX_BUFFER:
        del buf[: len(buf) - MAX_BUFFER]

    # broadcast
    dead = []
    for ws in CLIENTS.get(session_id, set()):
        try:
            await ws.send_text(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        CLIENTS[session_id].discard(ws)
    return {"ok": True}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
```

**Run hub**

```bash
cd hub
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python server.py
# Hub at ws://localhost:8080/ws/<session>
# Ingest endpoint: POST http://localhost:8080/ingest/<session>
```

---

## 3) Run Gemini via PTY wrapper

**`wrapper/gemini_wrapper.py`**

```python
#!/usr/bin/env python3
import os, pty, select, sys, shlex, requests, threading, time, tty

HUB = os.environ.get("HUB", "http://localhost:8080")
SESSION = os.environ.get("SESSION_ID", "dev")
CMD = shlex.split(os.environ.get("AGENT_CMD", "gemini chat"))
CAPTURE_STDIN = os.environ.get("CAPTURE_STDIN", "0") == "1"  # optional: mirror what you type

def post(kind: str, line: str):
    try:
        requests.post(f"{HUB}/ingest/{SESSION}",
                      json={"type": kind, "line": line},
                      timeout=2)
    except Exception:
        pass

pid, fd = pty.fork()
if pid == 0:
    # child: replace process with gemini
    os.execvp(CMD[0], CMD)

def reader():
    """Read from PTY (Gemini stdout/stderr) and forward lines to hub + local stdout."""
    while True:
        r, _, _ = select.select([fd], [], [], 0.05)
        if fd in r:
            out = os.read(fd, 4096)
            if not out:
                break
            # mirror locally
            sys.stdout.buffer.write(out); sys.stdout.flush()
            # split and forward clean lines
            for raw in out.split(b"\n"):
                s = raw.decode(errors="ignore").rstrip("\r").strip()
                if s:
                    post("stdout", s)

def stdin_mirror():
    """
    Optional: what *you* type is also sent to hub as 'stdin'.
    This is purely for observability — Gemini still consumes it normally.
    """
    # put stdin into raw mode to capture keystrokes including Enter
    try:
        tty.setraw(sys.stdin.fileno())
    except Exception:
        pass

    buf = b""
    while True:
        r, _, _ = select.select([sys.stdin], [], [], 0.05)
        if sys.stdin in r:
            ch = os.read(sys.stdin.fileno(), 1)
            if not ch:
                break
            # write through to the PTY so Gemini receives it
            os.write(fd, ch)
            buf += ch
            if ch in (b"\r", b"\n"):
                line = buf.decode(errors="ignore").strip()
                if line:
                    post("stdin", line)
                buf = b""

t = threading.Thread(target=reader, daemon=True)
t.start()

if CAPTURE_STDIN:
    stdin_mirror()
else:
    # pass-through: copy host stdin to pty, but don't mirror
    while True:
        r, _, _ = select.select([sys.stdin], [], [], 0.05)
        if sys.stdin in r:
            ch = os.read(sys.stdin.fileno(), 1)
            if not ch:
                break
            os.write(fd, ch)
```

**Run wrapper**

```bash
cd wrapper
export HUB=http://localhost:8080
export SESSION_ID=dev
export AGENT_CMD="gemini chat"
# optional: also mirror your keystrokes to the web viewer
export CAPTURE_STDIN=1
python gemini_wrapper.py
```

* You’ll see Gemini CLI locally as usual.
* The hub now receives:

  * `{ "type": "stdout", "line": "..." }` for Gemini output
  * `{ "type": "stdin",  "line": "..." }` if `CAPTURE_STDIN=1`

---

## 4) Open the sample web page

**`web/index.html`**

```html
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Nayak • Gemini Stream (MVP)</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    body { background:#0b1220; color:#d6e4ff; font-family: ui-monospace, Menlo, monospace; margin:0; }
    header { padding:12px 16px; border-bottom:1px solid #1d2a44; position:sticky; top:0; background:#0b1220;}
    .wrap { padding:12px 16px; }
    .line { white-space:pre-wrap; word-break:break-word; margin:6px 0; }
    .tag  { font-size:11px; padding:2px 6px; border-radius:6px; margin-right:8px; }
    .stdout { background:#102347; }
    .stdin  { background:#243b6b; }
    .meta { color:#8aa4d6; font-size:12px; }
    #status { font-size:12px; color:#8aa4d6; }
    .row { display:flex; gap:8px; align-items:center; }
    input { background:#0a1326; border:1px solid #1d2a44; border-radius:8px; color:#d6e4ff; padding:6px 8px; }
    button { background:#79c1ff; color:#0b1220; border:none; border-radius:8px; padding:6px 10px; font-weight:700; }
  </style>
</head>
<body>
  <header class="row">
    <div><strong>Nayak</strong> · <span id="sidLabel">session: dev</span></div>
    <div id="status" style="margin-left:auto">connecting…</div>
  </header>
  <div class="wrap">
    <div class="row">
      <label>Hub WS:</label>
      <input id="wsurl" size="40" value="ws://localhost:8080/ws/dev">
      <button id="connect">Connect</button>
    </div>
    <div id="log"></div>
  </div>

  <script>
    let ws;
    const log = document.getElementById('log');
    const status = document.getElementById('status');
    const wsurl = document.getElementById('wsurl');
    const connectBtn = document.getElementById('connect');
    const sidLabel = document.getElementById('sidLabel');

    function appendLine(obj) {
      const div = document.createElement('div');
      div.className = 'line';
      const tag = document.createElement('span');
      tag.className = 'tag ' + (obj.type || 'stdout');
      tag.textContent = (obj.type || 'stdout').toUpperCase();
      const txt = document.createElement('span');
      txt.textContent = obj.line || JSON.stringify(obj);
      div.appendChild(tag);
      div.appendChild(txt);
      log.appendChild(div);
      // autoscroll
      window.scrollTo(0, document.body.scrollHeight);
    }

    function connect(url) {
      try { if (ws) ws.close(); } catch(e){}
      ws = new WebSocket(url);
      status.textContent = 'connecting…';
      ws.onopen = () => { status.textContent = 'connected'; };
      ws.onclose = () => { status.textContent = 'disconnected'; };
      ws.onerror = () => { status.textContent = 'error'; };
      ws.onmessage = (evt) => {
        try { const obj = JSON.parse(evt.data); appendLine(obj); }
        catch { appendLine({ type:'stdout', line: evt.data }); }
      };
    }

    connectBtn.onclick = () => {
      const url = wsurl.value.trim();
      const sid = url.split('/').pop();
      sidLabel.textContent = 'session: ' + sid;
      connect(url);
    };

    // auto-connect on load
    connect(wsurl.value);
  </script>
</body>
</html>
```

**Open** `web/index.html` in your browser.

* If hub runs on a different host, change `ws://localhost:8080/ws/dev` accordingly.

---

## 5) Test flow

1. **Start hub**

```bash
cd hub && source .venv/bin/activate
python server.py
```

2. **Run wrapper**

```bash
cd wrapper
export HUB=http://localhost:8080
export SESSION_ID=dev
export AGENT_CMD="gemini chat"
export CAPTURE_STDIN=1   # optional: mirror your typing
python gemini_wrapper.py
```

3. **Open viewer**
   Open `web/index.html` → you should see:

* `STDOUT` lines as Gemini prints
* `STDIN` lines (if you enabled `CAPTURE_STDIN=1`), i.e., what you type

> If you only want strict read-only output, leave `CAPTURE_STDIN` unset.

---

## Notes / gotchas

* **No persistence**: this MVP holds a small in-memory buffer only.
* **No auth**: lock down CORS and add tokens before exposing externally.
* **ANSI colors**: Gemini CLI may emit ANSI codes; you can strip them server-side if needed.
* **Network**: If viewing from phone/laptop, ensure the browser can reach the hub (`ws://<hub-ip>:8080/ws/<session>`).

---

## What to extend next (still simple)

* **SSE fallback** for environments that block WS.
* **Basic auth**: Add a shared `?token=` on WS and a bearer for `/ingest`.
* **Diff/test parsing**: Tag lines to render richer UI badges in the viewer.
* **Multiple sessions**: Add a tiny `/sessions` list endpoint and dropdown in the web page.

---

That’s the whole MVP: **Gemini CLI wrapped → hub → browser**.
If you want, I can package this into a small repo zip with folders/files already laid out so your dev can run it immediately.
