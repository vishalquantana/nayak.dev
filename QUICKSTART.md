# Nayak MVP - Quick Start Guide

This guide will help you get the Nayak MVP system running quickly.

## What's Built

The complete MVP system with these components:
- **Hub**: FastAPI server with WebSocket support (`hub/`)
- **Wrapper**: PTY wrapper for Gemini CLI (`wrapper/`)
- **Web Viewer**: Real-time browser interface (`web/`)
- **Demo Script**: Test the system without Gemini CLI (`test_demo.py`)

## Quick Test (No Gemini CLI Required)

1. **Start the Hub Server**:
   ```bash
   cd hub
   source .venv/bin/activate
   python -c "import uvicorn; from server import app; uvicorn.run(app, host='0.0.0.0', port=8081)"
   ```

2. **Open the Web Viewer**:
   ```bash
   open web/index.html
   ```
   The viewer will auto-connect to `ws://localhost:8081/ws/dev`

3. **Run the Demo**:
   ```bash
   python test_demo.py
   ```
   You'll see simulated Gemini conversation appear in the web viewer!

## Using with Real Gemini CLI

If you have Gemini CLI installed:

1. **Start the Hub** (same as above)

2. **Run the Wrapper**:
   ```bash
   cd wrapper
   export HUB=http://localhost:8081
   export SESSION_ID=dev
   export AGENT_CMD="gemini chat"
   export CAPTURE_STDIN=1  # Optional: mirror your typing
   python gemini_wrapper.py
   ```

3. **Open Web Viewer** and interact with Gemini - everything will stream live!

## Project Structure

```
nayak.dev/
├── hub/
│   ├── .venv/              # Python virtual environment
│   ├── requirements.txt    # FastAPI dependencies
│   └── server.py          # WebSocket hub server
├── wrapper/
│   └── gemini_wrapper.py  # PTY wrapper (executable)
├── web/
│   └── index.html         # WebSocket client viewer
├── test_demo.py           # Demo script
├── readme.md              # Original detailed README
└── QUICKSTART.md          # This file
```

## Features Demonstrated

✅ **Real-time streaming**: Terminal output → WebSocket → Browser  
✅ **Session management**: Multiple sessions supported  
✅ **Input/Output tracking**: Both stdin and stdout captured  
✅ **Modern UI**: Dark theme, auto-scroll, message tagging  
✅ **No persistence**: Lightweight in-memory buffering  
✅ **CORS enabled**: Ready for cross-origin requests  

## Next Steps

This MVP proves the core concept. Ready to extend with:
- Authentication & authorization
- Persistent storage
- Multiple session management UI
- ANSI color support
- SSE fallback for WebSocket-restricted environments

---

**Status**: ✅ **WORKING** - Hub running on port 8081, web viewer connected, demo successful!