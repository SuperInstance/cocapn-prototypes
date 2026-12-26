"""Tests for the PLATO Presence Scale prototype backend.

`pps_backend.py` lives at the repository root and the project is not
installed by CI, so the repository root is put on `sys.path` explicitly.
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pps_backend  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A test client wired to a throwaway survey database."""
    monkeypatch.setattr(pps_backend, "SURVEY_DB", str(tmp_path / "pps.jsonl"))
    return pps_backend.app.test_client()


def submit(client, **payload):
    response = client.post("/pps/submit", json=payload)
    assert response.status_code == 200
    return response.get_json()


def stored_records():
    with open(pps_backend.SURVEY_DB, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def test_submit_records_the_response(client):
    body = submit(
        client,
        room="kitchen",
        agent="agent-7",
        score=0.8,
        responses={"q1": 4},
        session_duration_sec=120,
        tile_count=9,
    )
    assert body == {"status": "recorded", "score": 0.8}


def test_submit_persists_the_record(client):
    submit(client, room="kitchen", agent="agent-7", score=0.5)
    records = stored_records()
    assert len(records) == 1
    assert records[0]["room"] == "kitchen"
    assert records[0]["agent"] == "agent-7"
    assert records[0]["score"] == 0.5


def test_submit_defaults_missing_fields(client):
    submit(client, score=0.1)
    record = stored_records()[0]
    assert record["room"] == "unknown"
    assert record["agent"] == "unknown"
    assert record["score"] == 0.1
    assert record["tile_count"] is None


def test_submit_stores_a_timezone_aware_utc_timestamp(client):
    """The stored timestamp must be unambiguous UTC (datetime.utcnow() is deprecated)."""
    from datetime import datetime

    submit(client, room="kitchen", score=0.5)
    timestamp = stored_records()[0]["timestamp"]
    assert timestamp.endswith("+00:00")
    assert datetime.fromisoformat(timestamp).utcoffset().total_seconds() == 0


def test_submit_appends_multiple_records(client):
    submit(client, room="kitchen", score=0.5)
    submit(client, room="kitchen", score=0.7)
    assert len(stored_records()) == 2


def test_stats_without_any_data_is_404(client):
    response = client.get("/pps/stats/kitchen")
    assert response.status_code == 404
    assert response.get_json() == {"error": "no data"}


def test_stats_for_an_unknown_room_is_404(client):
    submit(client, room="kitchen", score=0.5)
    response = client.get("/pps/stats/bathroom")
    assert response.status_code == 404
    assert response.get_json() == {"error": "no data for room"}


def test_stats_computes_the_summary(client):
    submit(client, room="kitchen", score=0.2)
    submit(client, room="kitchen", score=0.4)
    submit(client, room="bathroom", score=0.9)

    body = client.get("/pps/stats/kitchen").get_json()
    assert body["room"] == "kitchen"
    assert body["n"] == 2
    assert body["mean"] == 0.3
    assert body["median"] == 0.3
    assert body["min"] == 0.2
    assert body["max"] == 0.4


def test_stats_of_a_single_record_has_zero_stdev(client):
    submit(client, room="kitchen", score=0.5)
    body = client.get("/pps/stats/kitchen").get_json()
    assert body["n"] == 1
    assert body["stdev"] == 0


def test_bpi_endpoint_describes_the_formula(client):
    body = client.get("/pps/bpi/kitchen").get_json()
    assert body["room"] == "kitchen"
    assert "BPI" in body["formula"]
    assert set(body["components"]) == {
        "dwell_time_norm",
        "return_rate",
        "scroll_depth",
        "latency_inv",
        "cross_ref_rate",
    }
