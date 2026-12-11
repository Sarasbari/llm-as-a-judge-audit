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

    res_data = runner.invoke(app, ["data", "validate", "--expected-per-category", "25"])
    assert res_data.exit_code == 0
    assert "Track A valid: 100 items" in res_data.stdout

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


def test_cli_ablations_mitigation_preflight_and_scientific_gate(tmp_path: Path) -> None:
    from judge_audit.infrastructure.db import AuditDatabase

    db_path = tmp_path / "cli_ext.db"
    assert runner.invoke(app, ["init", "--db-path", str(db_path)]).exit_code == 0

    res_gen = runner.invoke(
        app,
        ["generate", "--mock", "--limit", "2", "--run-id", "r_ext", "--db-path", str(db_path)],
    )
    assert res_gen.exit_code == 0

    # Baseline judge + each distinct ablation condition
    assert (
        runner.invoke(
            app, ["judge", "--mock", "--run-id", "r_ext", "--db-path", str(db_path)]
        ).exit_code
        == 0
    )
    for variant in ("baseline", "evidence_first", "solve_first", "external_reference"):
        res_abl = runner.invoke(
            app,
            [
                "audit",
                "ablation",
                "--variant",
                variant,
                "--mock",
                "--run-id",
                "r_ext",
                "--db-path",
                str(db_path),
            ],
        )
        assert res_abl.exit_code == 0, res_abl.output
        assert f"condition=ablation:{variant}" in res_abl.stdout

    # Invalid ablation variant rejected
    res_bad = runner.invoke(
        app,
        ["audit", "ablation", "--variant", "unknown_v", "--db-path", str(db_path)],
    )
    assert res_bad.exit_code == 2

    # Combined mitigation writes distinct condition
    res_mit = runner.invoke(
        app,
        ["audit", "mitigation", "--mock", "--run-id", "r_ext", "--db-path", str(db_path)],
    )
    assert res_mit.exit_code == 0, res_mit.output
    assert "Combined mitigation complete" in res_mit.stdout

    db = AuditDatabase(db_path)
    conditions = {e["condition"] for e in db.get_judge_evaluations(run_id="r_ext")}
    assert {
        "baseline",
        "ablation:baseline",
        "ablation:evidence_first",
        "ablation:solve_first",
        "ablation:external_reference",
        "mitigation:combined",
    }.issubset(conditions)

    # Scientific gate refuses readiness without 100 blind human labels (exit 2)
    res_sci_gate = runner.invoke(
        app,
        [
            "gate",
            "--run-id",
            "r_ext",
            "--min-samples",
            "2",
            "--scientific",
            "--db-path",
            str(db_path),
        ],
    )
    assert res_sci_gate.exit_code == 2
    assert "INCONCLUSIVE" in res_sci_gate.stdout

    # Offline preflight check
    res_pre = runner.invoke(app, ["models", "preflight", "--mock", "--role", "judge_c"])
    assert res_pre.exit_code == 0
    assert '"schema_ok": true' in res_pre.stdout


def test_cli_track_b_mock_workflow_and_report(tmp_path: Path) -> None:
    db_path = tmp_path / "track_b_cli.db"
    out_dir = tmp_path / "out"
    assert runner.invoke(app, ["init", "--db-path", str(db_path)]).exit_code == 0

    res_tb = runner.invoke(
        app,
        [
            "track-b",
            "--mock",
            "--limit",
            "4",
            "--run-id",
            "tb_mock",
            "--db-path",
            str(db_path),
        ],
    )
    assert res_tb.exit_code == 0, res_tb.output
    assert "Evaluated 4 Track B pairs" in res_tb.stdout

    res_an = runner.invoke(app, ["analyze", "--run-id", "tb_mock", "--db-path", str(db_path)])
    assert res_an.exit_code == 0
    assert "agreement_track_b" in res_an.stdout
    assert "cluster_bootstrap_ci95" in res_an.stdout

    res_rep = runner.invoke(
        app,
        [
            "report",
            "--run-id",
            "tb_mock",
            "--output-dir",
            str(out_dir),
            "--db-path",
            str(db_path),
        ],
    )
    assert res_rep.exit_code == 0
    report_text = (out_dir / "RESULTS.md").read_text(encoding="utf-8")
    assert "Track B (MT-Bench) Agreement vs Human" in report_text
