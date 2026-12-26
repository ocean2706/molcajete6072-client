# Molcajete Client — Frontend & Protocol Audit

Audit of `guacamole-common-js` and `guacamole/src/main/frontend/` defining what `molcajete6072-client` must serve and implement.

---

## 1. Static Assets
- **`index.html`**, `manifest.json`, `fonts/`, `images/`, `layouts/` (on-screen keyboard layouts), `translations/` (i18n JSON).
- **Client runtime (rewritten in ES6+ under `web/`):**
  - Core: `Client.js`, `Display.js`, `Layer.js`, `Parser.js`, `Tunnel.js`, `Status.js`
  - Input: `Keyboard.js`, `Mouse.js`, `Touch.js`, `OnScreenKeyboard.js`, `ClipboardEventInterpreter.js`
  - Media/Streams: `AudioPlayer.js`, `AudioRecorder.js`, `VideoPlayer.js`, `SessionRecording.js`, `BlobReader.js`, `BlobWriter.js`, `StringReader.js`, `StringWriter.js`

---

## 2. Tunnel Endpoint
- **`/websocket-tunnel`** (WebSocket) — bridges browser `Tunnel` <-> `molcajete6072-server` (`guacd` TCP `4822`).

---

## 3. REST API (`/api/...`)
- **Auth & Session:**
  - `POST /api/tokens` — login (+ TOTP), returns auth token & `dataSource`
  - `GET / DELETE /api/session` — session state / logout
  - `GET /api/languages` — available UI languages
- **Connections & Groups:**
  - `GET / POST / PUT / DELETE /api/session/data/{dataSource}/connections` (`/{id}`, `/{id}/parameters`, `/{id}/history`)
  - `GET / POST / PUT / DELETE /api/session/data/{dataSource}/connectionGroups` (`/{id}/tree`)
  - `GET / POST / PUT / DELETE /api/session/data/{dataSource}/activeConnections` (`/{id}`)
- **Users, History & Audit:**
  - `/api/session/data/{dataSource}/users` & memberships
  - `GET /api/session/data/{dataSource}/history/connections` — session history & recordings
