import json
import asyncio
from typing import Dict, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn
import os

app = FastAPI(title="Nayak Hub (MVP)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

# Serve the web viewer
@app.get("/")
async def serve_viewer():
    web_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web", "index.html")
    return FileResponse(web_path)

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