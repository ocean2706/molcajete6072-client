import asyncio
import os
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

DAEMON_HOST = os.getenv("MOLCAJETE_DAEMON_HOST", "127.0.0.1")
DAEMON_PORT = int(os.getenv("MOLCAJETE_DAEMON_PORT", "4822"))
WEB_DIR = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="Molcajete Web Client")


@app.websocket("/websocket-tunnel")
async def websocket_tunnel(ws: WebSocket):
    await ws.accept()
    reader, writer = await asyncio.open_connection(DAEMON_HOST, DAEMON_PORT)

    async def ws_to_daemon():
        try:
            while True:
                data = await ws.receive_text()
                writer.write(data.encode("utf-8"))
                await writer.drain()
        except WebSocketDisconnect:
            pass

    async def daemon_to_ws():
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                await ws.send_text(chunk.decode("utf-8", errors="replace"))
        except Exception:
            pass

    await asyncio.gather(ws_to_daemon(), daemon_to_ws())
    writer.close()


app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
