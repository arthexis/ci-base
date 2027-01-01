import json

import pytest

from artifact_manifest import seal, verify
from ci_timing import timing

REV = "a" * 40


def job(ident, name, start, end, conclusion="success"):
    return dict(id=ident, name=name, status="completed", conclusion=conclusion,
                started_at=f"2027-01-01T10:00:{start:02}Z",
                completed_at=f"2027-01-01T10:00:{end:02}Z", steps=[])


def test_observed_parallel_duration_and_partial():
    data = {"jobs": [job(1, "unit", 0, 30), job(2, "integration", 10, 40), job(3, "pilot", 0, 0, "skipped")]}
    report = timing(data)
    assert report["complete"]
    assert report["observed_job_span_seconds"] == 40
    assert report["runner_seconds"] == 60
    assert report["average_parallel_jobs"] == 1.5 and report["skipped"] == 1
    data["jobs"].append(dict(id=4, name="pending", status="in_progress"))
    assert timing(data)["outstanding"] == ["pending"]
    assert not timing(data)["complete"]


def test_job_evidence_duplicate_and_reverse():
    with pytest.raises(ValueError):
        timing([{"jobs": [job(1, "a", 0, 5)]}, {"jobs": [job(1, "a", 0, 5)]}])
    with pytest.raises(ValueError):
        timing({"jobs": [job(1, "a", 10, 0)]})


def test_manifest_exact_inventory_and_revision(tmp_path):
    root = tmp_path / "inputs"
    root.mkdir()
    (root / "a").write_bytes(b"abc")
    info = json.dumps(seal(root, REV)).encode()
    verify(root, REV, info)
    with pytest.raises(ValueError):
        verify(root, "b" * 40, info)
    (root / "a").write_bytes(b"xyz")
    with pytest.raises(ValueError):
        verify(root, REV, info)
    (root / "a").write_bytes(b"abc")
    (root / "extra").touch()
    with pytest.raises(ValueError):
        verify(root, REV, info)


def test_manifest_refuses_symlink_and_duplicate_json(tmp_path):
    external = tmp_path / "outside"
    external.write_bytes(b"private")
    root = tmp_path / "inputs"
    root.mkdir()
    (root / "link").symlink_to(external)
    with pytest.raises(ValueError):
        seal(root, REV)
    (root / "link").unlink()
    (root / "a").touch()
    with pytest.raises(ValueError):
        verify(root, REV, b'{"version":1,"version":1}')

def test_step_times_and_job_pagination():
    item = job(1, "unit", 0, 10)
    item["steps"] = [dict(name="tests", status="completed", conclusion="success",
                          started_at="2027-01-01T10:00:01Z", completed_at="2027-01-01T10:00:09Z")]
    report = timing([{"jobs": [item], "total_count": 1}])
    assert report["steps"] == [{"job": "unit", "step": "tests", "seconds": 8.0}]
    with pytest.raises(ValueError):
        timing({"jobs": [item], "total_count": 2})
