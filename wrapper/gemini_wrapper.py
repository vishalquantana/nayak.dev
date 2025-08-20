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