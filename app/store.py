import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from .config import settings

_lock = Lock()

def _path(job_id: str) -> Path:
    return settings.storage_dir / "jobs" / f"{job_id}.json"

def create_job(job_id: str, payload: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    item = {"job_id": job_id, "state": "queued", "progress": 0, "message": "Queued", "analysis": None, "results": None, "error": None, "created_at": now, "updated_at": now, **payload}
    _path(job_id).parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        _path(job_id).write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return item

def get_job(job_id: str) -> dict | None:
    p = _path(job_id)
    if not p.exists(): return None
    return json.loads(p.read_text(encoding="utf-8"))

def update_job(job_id: str, **changes) -> dict:
    item = get_job(job_id)
    if item is None: raise KeyError(job_id)
    item.update(changes)
    item["updated_at"] = datetime.now(timezone.utc).isoformat()
    with _lock:
        _path(job_id).write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return item
