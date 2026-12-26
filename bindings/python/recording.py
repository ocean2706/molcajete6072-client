"""Session recording (.guac) storage and playback helpers for Molcajete."""

import os
from pathlib import Path

RECORDINGS_DIR = Path(os.getenv("MOLCAJETE_RECORDINGS_DIR", Path(__file__).resolve().parent / "recordings"))


class RecordingWriter:
    def __init__(self, session_id: str):
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        self.path = RECORDINGS_DIR / f"{session_id}.guac"
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, frame: str) -> None:
        self._fh.write(frame)
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def list_recordings() -> list[dict]:
    if not RECORDINGS_DIR.exists():
        return []
    return [
        {"session_id": p.stem, "size_bytes": p.stat().st_size, "path": str(p.name)}
        for p in sorted(RECORDINGS_DIR.glob("*.guac"), reverse=True)
    ]


def get_recording_path(session_id: str) -> Path | None:
    p = RECORDINGS_DIR / f"{session_id}.guac"
    return p if p.exists() else None
