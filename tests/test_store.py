import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import store as store_module
from jobhunt.store import Store, StoreError


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_existing_trackers_load_and_save_as_utf8_without_losing_history(tmp_path, encoding):
    path = tmp_path / "seen.json"
    original = {"job:1": {"reason": "Python \u2022 internship", "applied": True, "emailed": True}}
    path.write_bytes(json.dumps(original, ensure_ascii=False).encode(encoding))
    tracker = Store(path)
    assert tracker.data == original
    tracker.save()
    assert json.loads(path.read_text(encoding="utf-8")) == original


@pytest.mark.parametrize("raw", [b'{"job":', b'[]', b'{"job":null}'])
def test_invalid_tracker_is_preserved_instead_of_reset(tmp_path, raw):
    path = tmp_path / "seen.json"
    path.write_bytes(raw)
    with pytest.raises(StoreError):
        Store(path)
    assert path.read_bytes() == raw


def test_interrupted_replace_keeps_original_tracker(tmp_path, monkeypatch):
    path = tmp_path / "seen.json"
    original = b'{"job:1":{"applied":true}}'
    path.write_bytes(original)
    tracker = Store(path)
    tracker.data["job:2"] = {"applied": False}
    def fail_replace(*args):
        raise OSError("simulated interrupted save")
    monkeypatch.setattr(store_module.os, "replace", fail_replace)
    with pytest.raises(OSError):
        tracker.save()
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_concurrent_store_merge(tmp_path):
    path = tmp_path / "seen.json"
    store_a = Store(path)
    store_b = Store(path)

    from jobhunt.fetch import Job
    job1 = Job(job_id="test:1", ats="greenhouse", company="A", title="Role 1",
               location="Remote", url="https://a.com", description="Desc")
    job2 = Job(job_id="test:2", ats="greenhouse", company="B", title="Role 2",
               location="Remote", url="https://b.com", description="Desc")

    # Store A records job1
    store_a.record([job1], emailed=False)
    # Store B records job2 and marks job1 applied
    store_b.record([job2], emailed=True)
    store_b.mark_applied("test:1")

    # Now Store A records another job
    job3 = Job(job_id="test:3", ats="greenhouse", company="C", title="Role 3",
               location="Remote", url="https://c.com", description="Desc")
    store_a.record([job3], emailed=False)

    # Reload store from disk
    final_store = Store(path)
    assert "test:1" in final_store.data
    assert "test:2" in final_store.data
    assert "test:3" in final_store.data
    assert final_store.data["test:1"]["applied"] is True
    assert final_store.data["test:2"]["emailed"] is True


def test_export_csv_includes_emailed_column(tmp_path):
    import csv
    from jobhunt.fetch import Job

    store = Store(tmp_path / "seen.json")
    j_emailed = Job(job_id="test:1", ats="greenhouse", company="Acme",
                    title="Backend Intern", location="Bengaluru",
                    url="https://example.invalid/1", description="d", score=8.0, reason="fit")
    j_preview = Job(job_id="test:2", ats="lever", company="Beta",
                    title="SWE Intern", location="Bengaluru",
                    url="https://example.invalid/2", description="d", score=6.0, reason="near")
    store.record([j_emailed], emailed=True)
    store.record([j_preview], emailed=False)

    csv_path = store.export_csv(tmp_path / "out" / "tracker.csv")
    with csv_path.open(encoding="utf-8") as fh:
        rows = {row["job_id"]: row for row in csv.DictReader(fh)}

    assert rows["test:1"]["emailed"] == "True"
    assert rows["test:2"]["emailed"] == "False"
