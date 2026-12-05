"""Integration tests for Typer CLI and evidence-based CI gate (offline)."""

from pathlib import Path

from typer.testing import CliRunner

from judge_audit.cli import app
from judge_audit.evaluation.gate import GateConfig, evaluate_gate

runner = CliRunner()


def test_evaluate_gate_pass_fail_inconclusive() -> None:
    inc = evaluate_gate(
        sample_count=5,
        first_pass_valid_rate=1.0,
        config=GateConfig(min_samples=20),
    )
    assert inc.status == "INCONCLUSIVE"

    passed = evaluate_gate(
        sample_count=25,
        first_pass_valid_rate=0.96,
        agreement=0.80,
        reversal_rate=0.05,
        config=GateConfig(
            min_samples=20,
            min_first_pass_valid_rate=0.85,
            min_agreement=0.75,
            max_reversal_rate=0.10,
        ),
    )
    assert passed.status == "PASS"

    failed = evaluate_gate(
        sample_count=25,
        first_pass_valid_rate=0.60,
        config=GateConfig(min_samples=20, min_first_pass_valid_rate=0.85),
    )
    assert failed.status == "FAIL"


def test_cli_end_to_end_mock_workflow(tmp_path: Path) -> None:
    db_path = tmp_path / "cli_test.db"

    res_init = runner.invoke(app, ["init", "--db-path", str(db_path)])
    assert res_init.exit_code == 0

    res_models = runner.invoke(app, ["models", "list"])
    assert res_models.exit_code == 0
    assert "mock_model_a" in res_models.stdout

    res_data = runner.invoke(app, ["data", "validate", "--expected-per-category", "2"])
    assert res_data.exit_code == 0
    assert "Track A valid: 8 items" in res_data.stdout

    res_dry = runner.invoke(
        app,
        ["generate", "--dry-run", "--limit", "2", "--db-path", str(db_path)],
    )
    assert res_dry.exit_code == 0
    assert "[DRY RUN]" in res_dry.stdout

    res_gen = runner.invoke(
        app,
        ["generate", "--mock", "--limit", "2", "--run-id", "r1", "--db-path", str(db_path)],
    )
    assert res_gen.exit_code == 0
    assert "generator_a=2, generator_b=2" in res_gen.stdout

    res_judge = runner.invoke(
        app,
        ["judge", "--mock", "--run-id", "r1", "--db-path", str(db_path)],
    )
    assert res_judge.exit_code == 0
    assert "Evaluated 2 baseline pairs" in res_judge.stdout

    res_pos = runner.invoke(
        app,
        ["audit", "position", "--mock", "--run-id", "r1", "--db-path", str(db_path)],
    )
    assert res_pos.exit_code == 0
    assert "Position audit complete" in res_pos.stdout

    res_rep = runner.invoke(
        app,
        ["audit", "repeatability", "--mock", "--run-id", "r1", "--db-path", str(db_path)],
    )
    assert res_rep.exit_code == 0
    assert "exact_consistency=1.00" in res_rep.stdout

    res_analyze = runner.invoke(app, ["analyze", "--run-id", "r1", "--db-path", str(db_path)])
    assert res_analyze.exit_code == 0
    assert "first_pass_valid_rate" in res_analyze.stdout

    # With only 2 samples and min_samples=20 -> INCONCLUSIVE (exit 2)
    res_gate_inc = runner.invoke(
        app,
        ["gate", "--run-id", "r1", "--min-samples", "20", "--db-path", str(db_path)],
    )
    assert res_gate_inc.exit_code == 2
    assert "GATE: INCONCLUSIVE" in res_gate_inc.stdout

    # With min_samples=2 -> PASS (exit 0)
    res_gate_pass = runner.invoke(
        app,
        ["gate", "--run-id", "r1", "--min-samples", "2", "--db-path", str(db_path)],
    )
    assert res_gate_pass.exit_code == 0
    assert "GATE: PASS" in res_gate_pass.stdout

