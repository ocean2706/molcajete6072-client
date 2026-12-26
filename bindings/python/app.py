import asyncio
import os
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from auth import generate_totp_secret, hash_password, init_db, totp_uri, verify_password, verify_totp
from recording import RecordingWriter, get_recording_path, list_recordings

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
        "SELECT id, username, password_hash, totp_secret, role, enabled, company_id FROM users WHERE username = ?",
        (req.username,),
    ).fetchone()
    if not row or not row[5] or not verify_password(req.password, row[2]) or not verify_totp(row[3], req.totp):
        con.close()
        raise HTTPException(status_code=403, detail="Invalid credentials or TOTP")

    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {
        "user_id": row[0],
        "username": row[1],
        "role": row[4],
        "company_id": row[6],
        "created_at": int(time.time()),
    }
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
    rec = RecordingWriter(f"{sess['username']}-{int(time.time())}")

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
                text = chunk.decode("utf-8", errors="replace")
                rec.write(text)
                await ws.send_text(text)
        except Exception:
            pass

    await asyncio.gather(ws_to_daemon(), daemon_to_ws())
    rec.close()
    writer.close()


def require_admin(sess: dict = Depends(get_session)) -> dict:
    if sess.get("role") not in ("admin", "company_admin"):
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return sess


class CompanyCreate(BaseModel):
    name: str


class DatacenterCreate(BaseModel):
    company_id: int
    name: str
    location: str | None = None


@app.get("/api/session/data/sqlite/companies")
def list_companies(sess: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    if sess["role"] == "admin":
        rows = con.execute("SELECT id, name, created_at FROM companies").fetchall()
    else:
        rows = con.execute("SELECT id, name, created_at FROM companies WHERE id = ?", (sess.get("company_id"),)).fetchall()
    con.close()
    return {str(r[0]): {"id": r[0], "name": r[1], "created_at": r[2]} for r in rows}


@app.post("/api/session/data/sqlite/companies")
def create_company(req: CompanyCreate, sess: dict = Depends(require_admin)):
    if sess["role"] != "admin":
        raise HTTPException(status_code=403, detail="Global admin required")
    con = init_db(DB_PATH)
    cur = con.execute("INSERT INTO companies (name, created_at) VALUES (?, ?)", (req.name, int(time.time())))
    con.commit()
    cid = cur.lastrowid
    con.close()
    return {"id": cid, "name": req.name}


@app.get("/api/session/data/sqlite/datacenters")
def list_datacenters(sess: dict = Depends(get_session)):
    con = init_db(DB_PATH)
    if sess["role"] == "admin":
        rows = con.execute("SELECT id, company_id, name, location FROM datacenters").fetchall()
    else:
        rows = con.execute(
            "SELECT id, company_id, name, location FROM datacenters WHERE company_id = ?",
            (sess.get("company_id"),),
        ).fetchall()
    con.close()
    return {str(r[0]): {"id": r[0], "company_id": r[1], "name": r[2], "location": r[3]} for r in rows}


@app.post("/api/session/data/sqlite/datacenters")
def create_datacenter(req: DatacenterCreate, sess: dict = Depends(require_admin)):
    if sess["role"] == "company_admin" and req.company_id != sess.get("company_id"):
        raise HTTPException(status_code=403, detail="Cannot create datacenter for another company")
    con = init_db(DB_PATH)
    cur = con.execute(
        "INSERT INTO datacenters (company_id, name, location) VALUES (?, ?, ?)",
        (req.company_id, req.name, req.location),
    )
    con.commit()
    did = cur.lastrowid
    con.close()
    return {"id": did, "company_id": req.company_id, "name": req.name, "location": req.location}


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "user"


class ConnectionCreate(BaseModel):
    name: str
    protocol: str
    host: str
    port: int
    group_id: int | None = None


class GroupCreate(BaseModel):
    name: str


@app.get("/api/session/data/sqlite/users")
def list_users(_: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    rows = con.execute("SELECT id, username, role, enabled, created_at FROM users").fetchall()
    con.close()
    return {r[1]: {"id": r[0], "username": r[1], "role": r[2], "enabled": bool(r[3]), "created_at": r[4]} for r in rows}


@app.post("/api/session/data/sqlite/users")
def create_user(req: UserCreate, _: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    secret = generate_totp_secret()
    con.execute(
        "INSERT INTO users (username, password_hash, totp_secret, role, enabled, created_at) VALUES (?, ?, ?, ?, 1, ?)",
        (req.username, hash_password(req.password), secret, req.role, int(time.time())),
    )
    con.commit()
    con.close()
    return {"username": req.username, "role": req.role, "totp_uri": totp_uri(req.username, secret)}


@app.delete("/api/session/data/sqlite/users/{username}")
def delete_user(username: str, _: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    con.execute("DELETE FROM users WHERE username = ?", (username,))
    con.commit()
    con.close()
    return {"deleted": username}


@app.post("/api/session/data/sqlite/connections")
def create_connection(req: ConnectionCreate, sess: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    cur = con.execute(
        "INSERT INTO connections (name, protocol, host, port, group_id, owner_id) VALUES (?, ?, ?, ?, ?, ?)",
        (req.name, req.protocol, req.host, req.port, req.group_id, sess["user_id"]),
    )
    con.commit()
    cid = cur.lastrowid
    con.close()
    return {"identifier": str(cid), "name": req.name, "protocol": req.protocol, "host": req.host, "port": req.port}


@app.delete("/api/session/data/sqlite/connections/{conn_id}")
def delete_connection(conn_id: int, _: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    con.execute("DELETE FROM connections WHERE id = ?", (conn_id,))
    con.commit()
    con.close()
    return {"deleted": conn_id}


@app.get("/api/session/data/sqlite/userGroups")
def list_user_groups(_: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    rows = con.execute("SELECT id, name FROM user_groups").fetchall()
    con.close()
    return {r[1]: {"id": r[0], "name": r[1]} for r in rows}


@app.post("/api/session/data/sqlite/userGroups")
def create_user_group(req: GroupCreate, _: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    cur = con.execute("INSERT INTO user_groups (name) VALUES (?)", (req.name,))
    con.commit()
    gid = cur.lastrowid
    con.close()
    return {"id": gid, "name": req.name}


@app.get("/api/session/data/sqlite/connectionGroups")
def list_connection_groups(_: dict = Depends(get_session)):
    con = init_db(DB_PATH)
    rows = con.execute("SELECT id, name, parent_id FROM connection_groups").fetchall()
    con.close()
    return {str(r[0]): {"identifier": str(r[0]), "name": r[1], "parent_id": r[2]} for r in rows}


@app.post("/api/session/data/sqlite/connectionGroups")
def create_connection_group(req: GroupCreate, _: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    cur = con.execute("INSERT INTO connection_groups (name) VALUES (?)", (req.name,))
    con.commit()
    gid = cur.lastrowid
    con.close()
    return {"identifier": str(gid), "name": req.name}


@app.get("/api/session/data/sqlite/activeConnections")
def active_connections(_: dict = Depends(require_admin)):
    return {k: v for k, v in SESSIONS.items()}


@app.get("/api/session/data/sqlite/history/connections")
def connection_history(_: dict = Depends(require_admin)):
    con = init_db(DB_PATH)
    rows = con.execute(
        "SELECT id, user_id, action, detail, created_at FROM audit_log ORDER BY id DESC LIMIT 200"
    ).fetchall()
    con.close()
    return [{"id": r[0], "user_id": r[1], "action": r[2], "detail": r[3], "created_at": r[4]} for r in rows]


@app.get("/api/session/data/sqlite/history/recordings")
def history_recordings(_: dict = Depends(require_admin)):
    return list_recordings()


@app.get("/api/session/data/sqlite/history/recordings/{session_id}")
def get_recording(session_id: str, _: dict = Depends(require_admin)):
    p = get_recording_path(session_id)
    if not p:
        raise HTTPException(status_code=404, detail="Recording not found")
    return FileResponse(p, media_type="application/octet-stream", filename=p.name)


app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
