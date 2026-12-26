"""seen.json doubles as the dedupe index AND the application tracker."""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .fetch import Job


class StoreError(RuntimeError):
    """Tracker data cannot be safely read; never replace it with an empty store."""


@contextmanager
def _file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a+", encoding="utf-8")
    if sys.platform == "win32":
        import msvcrt
        for _ in range(10):
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.05)
        else:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            fh.close()
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            fh.close()
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass


class Store:
    def __init__(self, path: str | Path = "seen.json"):
        self.path = Path(path)
        self.data: dict[str, dict] = {}
        if self.path.exists():
            self.data = self._read(self.path)

    @staticmethod
    def _read(path: Path) -> dict[str, dict]:
        try:
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
                print(f"  ! {path}: legacy Windows encoding; next save will use UTF-8")
            data = json.loads(text)
            if not isinstance(data, dict) or not all(isinstance(row, dict) for row in data.values()):
                raise ValueError("expected an object of job records")
            return data
        except (UnicodeDecodeError, ValueError) as e:
            raise StoreError(f"cannot read {path}; original tracker preserved. Restore a valid backup.") from e

    def unseen(self, jobs: list[Job]) -> list[Job]:
        return [j for j in jobs if j.job_id not in self.data]

    def record(self, jobs: list[Job], emailed: bool) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for j in jobs:
            row = self.data.setdefault(j.job_id, {
                "first_seen": now,
                "applied": False,
                "applied_on": None,
            })
            row.update({
                "company": j.company,
                "title": j.title,
                "location": j.location,
                "url": j.url,
                "score": j.score,
                "reason": j.reason,
                "assessment": j.assessment,
                "emailed": bool(row.get("emailed")) or emailed,
            })
        self.save()

    def mark_applied(self, job_id: str) -> bool:
        if job_id not in self.data:
            return False
        self.data[job_id]["applied"] = True
        self.data[job_id]["applied_on"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.save()
        return True

    def stats(self) -> dict:
        return {
            "tracked": len(self.data),
            "emailed": sum(1 for v in self.data.values() if v.get("emailed")),
            "applied": sum(1 for v in self.data.values() if v.get("applied")),
        }

    def export_csv(self, path: str | Path = "out/tracker.csv") -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        cols = ["first_seen", "company", "title", "location", "score",
                "emailed", "reason", "applied", "applied_on", "url"]
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["job_id"] + cols, extrasaction="ignore")
            w.writeheader()
            for jid, row in sorted(self.data.items(),
                                   key=lambda kv: (kv[1].get("first_seen") or "") if isinstance(kv[1], dict) else "",
                                   reverse=True):
                normalized = dict(row) if isinstance(row, dict) else {}
                normalized["emailed"] = bool(normalized.get("emailed"))
                w.writerow({"job_id": jid, **normalized})
        return path

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f".{self.path.name}.lock")
        with _file_lock(lock_path):
            if self.path.exists():
                try:
                    disk_data = self._read(self.path)
                    for jid, row in disk_data.items():
                        if jid not in self.data:
                            self.data[jid] = row
                        else:
                            if row.get("applied") and not self.data[jid].get("applied"):
                                self.data[jid]["applied"] = True
                                if row.get("applied_on") and not self.data[jid].get("applied_on"):
                                    self.data[jid]["applied_on"] = row["applied_on"]
                            if row.get("emailed"):
                                self.data[jid]["emailed"] = True
                except StoreError:
                    pass
            descriptor, name = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
            temporary = Path(name)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                    json.dump(self.data, output, indent=2, ensure_ascii=False)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
