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
        self._loaded_state: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            self.data = self._read(self.path)
            self._snapshot_loaded()

    def _snapshot_loaded(self) -> None:
        self._loaded_state = {
            jid: {
                "applied": bool(row.get("applied")),
                "status": row.get("status", "new"),
                "notes": row.get("notes", ""),
            }
            for jid, row in self.data.items()
            if isinstance(row, dict)
        }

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
                "status": "new",
                "notes": "",
            })
            has_draft = isinstance(j.draft, dict) and any(bool(v) for v in j.draft.values())
            row.update({
                "ats": j.ats or row.get("ats"),
                "company": j.company,
                "title": j.title,
                "location": j.location,
                "url": j.url,
                "salary": j.salary or row.get("salary"),
                "posted_at": j.posted_at or row.get("posted_at"),
                "employment_type": j.employment_type or row.get("employment_type"),
                "score": j.score,
                "reason": j.reason,
                "assessment": j.assessment,
                "draft": dict(j.draft) if has_draft else row.get("draft", {}),
                "emailed": bool(row.get("emailed")) or emailed,
                "status": row.get("status") or ("applied" if row.get("applied") else "new"),
                "notes": row.get("notes", ""),
            })
        self.save()

    def merge_ci(self, remote_data: dict[str, dict]) -> dict[str, int]:
        """Merge remote CI seen.json records without overwriting user status/applied/notes."""
        added = 0
        updated = 0
        unchanged = 0
        sync_fields = (
            "ats",
            "company",
            "title",
            "location",
            "url",
            "salary",
            "posted_at",
            "employment_type",
            "score",
            "reason",
            "assessment",
            "draft",
        )
        for jid, remote in remote_data.items():
            if not isinstance(remote, dict):
                continue
            local = self.data.get(jid)
            if local is None:
                entry = dict(remote)
                entry.setdefault("applied", False)
                entry.setdefault("applied_on", None)
                entry.setdefault("status", "applied" if entry.get("applied") else "new")
                entry.setdefault("notes", "")
                self.data[jid] = entry
                added += 1
                continue

            changed = False
            for field in sync_fields:
                if field in remote and remote[field] is not None:
                    if field == "draft" and not (isinstance(remote[field], dict) and any(remote[field].values())):
                        continue
                    if field == "assessment" and not remote[field]:
                        continue
                    if local.get(field) != remote[field]:
                        local[field] = remote[field]
                        changed = True
            next_emailed = bool(local.get("emailed")) or bool(remote.get("emailed"))
            if bool(local.get("emailed")) != next_emailed:
                local["emailed"] = next_emailed
                changed = True

            if changed:
                updated += 1
            else:
                unchanged += 1

        if added > 0 or updated > 0:
            self.save()
        return {"added": added, "updated": updated, "unchanged": unchanged}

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
                            loaded = self._loaded_state.get(jid, {})
                            mem = self.data[jid]
                            applied_changed_here = bool(mem.get("applied")) != loaded.get("applied")
                            if not applied_changed_here and row.get("applied") and not mem.get("applied"):
                                mem["applied"] = True
                                if row.get("applied_on") and not mem.get("applied_on"):
                                    mem["applied_on"] = row["applied_on"]
                            if row.get("emailed"):
                                mem["emailed"] = True
                            status_changed_here = mem.get("status", "new") != loaded.get("status", "new")
                            if not status_changed_here and row.get("status") and row.get("status") != "new" and mem.get("status", "new") == "new":
                                mem["status"] = row["status"]
                            notes_changed_here = mem.get("notes", "") != loaded.get("notes", "")
                            if not notes_changed_here and row.get("notes") and not mem.get("notes"):
                                mem["notes"] = row["notes"]
                            if row.get("draft") and not mem.get("draft"):
                                mem["draft"] = row["draft"]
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
                self._snapshot_loaded()
            finally:
                temporary.unlink(missing_ok=True)
