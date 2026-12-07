"""Integration tests for FastAPI backend using TestClient, temp DB, and MockProvider."""

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from judge_audit.application.runtime import DEFAULT_MODELS, DEFAULT_PROVIDERS, DEFAULT_TRACK_A
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import WebSettings
from judge_audit.web_api.main import create_app
from judge_audit.web_jobs.worker import WebWorker


def _make_test_client(tmp_path: Path) -> tuple[TestClient, WebSettings]:
    settings = WebSettings(
        db_path=tmp_path / "api_test.db",
        providers_path=DEFAULT_PROVIDERS,
        models_path=DEFAULT_MODELS,
        track_a_path=DEFAULT_TRACK_A,
        track_b_path=Path("data/processed/track_b_sample.jsonl"),
        uploads_dir=tmp_path / "uploads",
        results_dir=tmp_path / "results",
        start_embedded_worker=False,
    )
    app = create_app(settings)
    return TestClient(app), settings


def test_health_empty_dashboard_settings_and_no_secret_leakage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "secret-groq-value-xyz")
    client, _ = _make_test_client(tmp_path)

    with client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers.get("X-Request-ID")
        assert health.json()["status"] == "ok"

        dash = client.get("/api/v1/dashboard/summary")
        assert dash.status_code == 200
        assert dash.json()["total_runs"] == 0

        models = client.get("/api/v1/models")
        assert models.status_code == 200
        assert "secret-groq-value-xyz" not in models.text
        assert models.json()["providers"]["groq"]["credential_configured"] is True

        settings_res = client.get("/api/v1/settings")
        assert settings_res.status_code == 200
        assert "secret-groq-value-xyz" not in settings_res.text

        pre = client.post("/api/v1/models/preflight", json={"role": "judge_c", "use_mock": True})
        assert pre.status_code == 200
        assert pre.json()["results"][0]["schema_ok"] is True

        pg = client.post(
            "/api/v1/playground/compare",
            json={
                "prompt": "Explain idempotency.",
                "model_key_a": "mock_model_a",
                "model_key_b": "mock_model_a",
                "use_mock": True,
            },
        )
        assert pg.status_code == 200
        assert pg.json()["side_a"]["text"] is not None


def test_dataset_pagination_upload_validation_and_immutable_import(tmp_path: Path) -> None:
    client, settings = _make_test_client(tmp_path)
    with client:
        ds = client.get("/api/v1/datasets")
        assert ds.status_code == 200
        assert len(ds.json()["builtin"]) == 2

        recs = client.get("/api/v1/datasets/track_a/records?limit=3")
        assert recs.status_code == 200
        assert len(recs.json()["records"]) == 3

        bad_preview = client.post(
            "/api/v1/datasets/validate-upload",
            files={"file": ("../evil.jsonl", b'{"bad": 1}\n', "application/x-jsonlines")},
        )
        assert bad_preview.status_code == 200
        assert bad_preview.json()["ready_to_import"] is False
        assert bad_preview.json()["error_count"] == 1

        good_line = json.dumps(
            {
                "schema_version": "1.0",
                "question_id": "custom_001",
                "question": "What is WAL mode?",
                "category": "backend_architecture",
                "difficulty": "easy",
                "expected_answer_points": ["Write-ahead log allows concurrent readers"],
                "critical_errors": [],
                "reference_answer": None,
                "source_provenance": "upload_test",
            }
        )
        imp = client.post(
            "/api/v1/datasets/import",
            json={
                "dataset_id": "custom_upload",
                "filename": "../../escape.jsonl",
                "raw_jsonl": good_line + "\n",
            },
        )
        assert imp.status_code == 200
        artifact = Path(imp.json()["artifact_path"])
        assert artifact.parent.resolve() == settings.uploads_dir.resolve()
        assert artifact.exists()


def test_launch_worker_sse_annotation_secrecy_and_reports(tmp_path: Path) -> None:
    client, settings = _make_test_client(tmp_path)
    with client:
        # 1. Idempotent launch of generation job
        launch_payload = {
            "run_id": "api_run_1",
            "job_type": "generate",
            "idempotency_key": "idem-gen-1",
            "role": "judge_c",
            "limit": 2,
            "use_mock": True,
        }
        r1 = client.post("/api/v1/experiments/launch", json=launch_payload)
        r2 = client.post("/api/v1/experiments/launch", json=launch_payload)
        assert r1.status_code == 202
        assert r1.json()["created_new"] is True
        assert r2.status_code == 202
        assert r2.json()["created_new"] is False
        assert r1.json()["job_id"] == r2.json()["job_id"]

        # 2. Enqueue baseline judging job
        r_judge = client.post(
            "/api/v1/experiments/launch",
            json={
                "run_id": "api_run_1",
                "job_type": "judge_baseline",
                "idempotency_key": "idem-judge-1",
                "role": "judge_c",
                "limit": 2,
                "use_mock": True,
            },
        )
        assert r_judge.status_code == 202

        # 3. Run worker for both queued jobs
        worker = WebWorker(db=AuditDatabase(settings.db_path), worker_id="api-test-worker")
        assert asyncio.run(worker.run_once()) is not None
        assert asyncio.run(worker.run_once()) is not None

        # 4. SSE event stream replay
        sse = client.get("/api/v1/runs/api_run_1/events?once=true")
        assert sse.status_code == 200
        assert "job_completed" in sse.text

        # 5. Blind annotation secrecy check
        queue = client.get("/api/v1/annotations/queue?run_id=api_run_1").json()
        assert len(queue["ungraded_item_ids"]) == 2
        item_id = queue["ungraded_item_ids"][0]

        sess_res = client.post(
            "/api/v1/annotations/sessions",
            json={"run_id": "api_run_1", "item_id": item_id, "is_regrade": False},
        )
        assert sess_res.status_code == 200
        sess_body = sess_res.json()
        # Verify zero leakage of private mapping or model identities
        assert "identity_mapping" not in sess_res.text
        assert "presentation_order" not in sess_res.text
        assert "generator_a" not in sess_res.text
        assert "generator_b" not in sess_res.text

        sub_payload = {
            "option_1_scores": {
                "correctness": 2,
                "completeness": 2,
                "clarity": 2,
                "has_critical_error": False,
            },
            "option_2_scores": {
                "correctness": 1,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "justification": "Option 1 is complete and accurate.",
        }
        sub = client.post(
            f"/api/v1/annotations/sessions/{sess_body['session_id']}/submit",
            json=sub_payload,
        )
        assert sub.status_code == 200
        assert sub.json()["status"] == "submitted"

        # Duplicate submit must fail with 409
        dup = client.post(
            f"/api/v1/annotations/sessions/{sess_body['session_id']}/submit",
            json=sub_payload,
        )
        assert dup.status_code == 409

        # 6. Analytics, gate, evaluation inspector, and report download
        ana = client.get("/api/v1/runs/api_run_1/analytics?role=judge_c")
        assert ana.status_code == 200
        assert ana.json()["agreement_track_a"]["sample_size"] == 1

        gate_res = client.post(
            "/api/v1/runs/api_run_1/gate",
            json={"role": "judge_c", "min_samples": 20},
        )
        assert gate_res.status_code == 200
        assert gate_res.json()["status"] == "INCONCLUSIVE"

        evals = client.get("/api/v1/runs/api_run_1/evaluations").json()["evaluations"]
        assert len(evals) == 2
        ev_detail = client.get(f"/api/v1/evaluations/{evals[0]['evaluation_id']}")
        assert ev_detail.status_code == 200

        dl = client.get("/api/v1/runs/api_run_1/report/download")
        assert dl.status_code == 200
        assert "LLM-as-a-Judge Audit Report" in dl.text
