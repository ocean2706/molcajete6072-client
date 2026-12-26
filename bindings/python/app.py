import asyncio
import os
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from auth import init_db, verify_password, verify_totp

DAEMON_HOST = os.getenv("MOLCAJETE_DAEMON_HOST", "127.0.0.1")
DAEMON_PORT = int(os.getenv("MOLCAJETE_DAEMON_PORT", "4822"))
DB_PATH = Path(os.getenv("MOLCAJETE_DB", Path(__file__).resolve().parent / "molcajete.db"))
WEB_DIR = Path(__file__).resolve().parents[2] / "web"

app = FastAPI(title="Molcajete Web Client")
SESSIONS: dict[str, dict] = {}


class LoginRequest(BaseModel):
    username: str
    password: str
    totp: str


def get_session(authorization: str | None = Header(default=None), token: str | None = Query(default=None)) -> dict:
    tok = token or (authorization.removeprefix("Bearer ").strip() if authorization else None)
    if not tok or tok not in SESSIONS:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return SESSIONS[tok]


@app.post("/api/tokens")
def login(req: LoginRequest):
    con = init_db(DB_PATH)
    row = con.execute(
        "SELECT id, username, password_hash, totp_secret, role, enabled FROM users WHERE username = ?",
        (req.username,),
    ).fetchone()
    if not row or not row[5] or not verify_password(req.password, row[2]) or not verify_totp(row[3], req.totp):
        con.close()
        raise HTTPException(status_code=403, detail="Invalid credentials or TOTP")

    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user_id": row[0], "username": row[1], "role": row[4], "created_at": int(time.time())}
    con.execute(
        "INSERT INTO audit_log (user_id, action, detail, created_at) VALUES (?, 'login', ?, ?)",
        (row[0], f"role={row[4]}", int(time.time())),
    )
    con.commit()
    con.close()
    return {"authToken": token, "username": row[1], "dataSource": "sqlite", "availableDataSources": ["sqlite"]}


@app.get("/api/session")
def session_info(sess: dict = Depends(get_session)):
    return sess


@app.delete("/api/session")
def logout(authorization: str | None = Header(default=None)):
    if authorization:
        SESSIONS.pop(authorization.removeprefix("Bearer ").strip(), None)
    return {"status": "logged_out"}


@app.get("/api/languages")
def languages():
    return {"en": "English"}


@app.get("/api/session/data/sqlite/connections")
def list_connections(sess: dict = Depends(get_session)):
    con = init_db(DB_PATH)
    if sess["role"] == "admin":
        rows = con.execute("SELECT id, name, protocol, host, port FROM connections").fetchall()
    else:
        rows = con.execute(
            "SELECT id, name, protocol, host, port FROM connections WHERE owner_id = ? OR owner_id IS NULL",
            (sess["user_id"],),
        ).fetchall()
    con.close()
    return {
        str(r[0]): {"identifier": str(r[0]), "name": r[1], "protocol": r[2], "host": r[3], "port": r[4]}
        for r in rows
    }


@app.websocket("/websocket-tunnel")
async def websocket_tunnel(ws: WebSocket, token: str | None = Query(default=None)):
    if not token or token not in SESSIONS:
        await ws.close(code=4401)
        return
    sess = SESSIONS[token]
    await ws.accept()
    reader, writer = await asyncio.open_connection(DAEMON_HOST, DAEMON_PORT)

    con = init_db(DB_PATH)
    con.execute(
        "INSERT INTO audit_log (user_id, action, detail, created_at) VALUES (?, 'tunnel_open', 'ws', ?)",
        (sess["user_id"], int(time.time())),
    )
    con.commit()
    con.close()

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
