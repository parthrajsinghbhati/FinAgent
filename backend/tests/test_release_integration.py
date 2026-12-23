"""Run against an isolated, migrated fixture database with FINAGENT_INTEGRATION=1."""

import csv
import io
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver

from finagent.agent_graph import build_graph
from finagent.auth import current_owner
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.investigations import checkpoint_connection, run_analysis
from finagent.main import app
from finagent.models import AnalysisRun
from finagent.worker import seed_fixture

pytestmark = pytest.mark.skipif(os.environ.get("FINAGENT_INTEGRATION") != "1", reason="requires isolated migrated PostgreSQL")


def test_private_history_export_replay_and_worker_resume(monkeypatch):
    monkeypatch.setattr(settings, "data_mode", "fixture")
    monkeypatch.setattr(settings, "groq_api_key", None)
    monkeypatch.setattr(settings, "typesafe_api_key", None)
    with SessionLocal.begin() as db:
        seed_fixture(db)
    owner_a = "user_test_" + uuid4().hex
    owner_b = "user_test_" + uuid4().hex
    owner = owner_a
    app.dependency_overrides[current_owner] = lambda: owner
    try:
        client = TestClient(app)
        goal = {
            "mode": "peer", "primary_issuer_id": "issuer_infosys", "peer_issuer_id": "issuer_wipro",
            "period_start": "2026-07-01", "period_end": "2026-09-30",
        }
        headers = {"Idempotency-Key": str(uuid4())}
        first = client.post("/v1/analysis-runs", json=goal, headers=headers)
        assert first.status_code == 202, first.text
        run_id = first.json()["id"]
        assert client.post("/v1/analysis-runs", json=goal, headers=headers).json()["id"] == run_id
        assert client.post("/v1/analysis-runs", json={**goal, "question": "Other question"}, headers=headers).status_code == 409
        owner = owner_b
        assert client.get(f"/v1/analysis-runs/{run_id}").status_code == 404
        assert client.get(f"/v1/reports/{run_id}/export.csv").status_code == 404
        assert client.get("/v1/analysis-runs").json() == []
        other = client.post("/v1/analysis-runs", json=goal, headers=headers)
        assert other.status_code == 202 and other.json()["id"] != run_id
        owner = owner_a

        # Simulate interruption after retrieval has durably written a checkpoint.
        with SessionLocal.begin() as db:
            run = db.get(AnalysisRun, run_id)
            run.status, run.attempts = "running", 1
            state = {"run_id": run_id, "request": run.request, "source_mode": "fixture", "trace": []}
        with checkpoint_connection() as connection:
            saver = PostgresSaver(connection)
            saver.setup()
            graph = build_graph(saver)
            config = {"configurable": {"thread_id": run_id}}
            graph.invoke(state, config, interrupt_after=["retrieve"])
            assert graph.get_state(config).next == ("verify",)
        assert run_analysis(run_id)
        finished = client.get(f"/v1/analysis-runs/{run_id}").json()
        assert finished["status"] in {"complete", "partial"}, finished
        assert finished["attempts"] == 2
        assert [step["node"] for step in finished["trace"]].count("prepare") == 1
        assert [step["node"] for step in finished["trace"]].count("retrieve") == 1
        assert any(f["label"] == "INFY − WIPRO difference" and float(f["value"]) == 24491.3 for f in finished["report"]["findings"])
        assert not run_analysis(run_id)
        assert client.get(f"/v1/analysis-runs/{run_id}").json()["report"] == finished["report"]
        assert client.get("/v1/reports").json()[0]["id"] == run_id
        csv_response = client.get(f"/v1/reports/{run_id}/export.csv")
        assert csv_response.status_code == 200
        rows = list(csv.DictReader(io.StringIO(csv_response.text)))
        assert any(row["citation_id"].startswith("fact-") for row in rows)
        fact_id = finished["report"]["verified_facts"][0]["id"]
        assert client.get(f"/v1/reports/{run_id}/citations/fact-{fact_id}").status_code == 200
        assert client.post(f"/v1/reports/{run_id}/feedback", json={"message": "Please review this source."}).status_code == 201
        owner = owner_b
        assert client.get(f"/v1/reports/{run_id}").status_code == 404
        assert client.get(f"/v1/reports/{run_id}/trace").status_code == 404
        assert client.post(f"/v1/reports/{run_id}/feedback", json={"message": "Cross account attempt."}).status_code == 404
    finally:
        app.dependency_overrides.pop(current_owner, None)
