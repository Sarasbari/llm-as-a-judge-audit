"""Integration tests for headless matplotlib charts, RESULTS.md, and CLI report command."""

from pathlib import Path

from typer.testing import CliRunner

from judge_audit.cli import app
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.reporting.markdown import generate_report

runner = CliRunner()


def test_generate_report_creates_charts_and_markdown_from_db(tmp_path: Path) -> None:
    db_path = tmp_path / "rep.db"
    db = AuditDatabase(db_path)
    db.create_run(run_id="r_rep", run_type="audit", config_snapshot={})
    db.upsert_item(item_id="q1", track="track_a", payload={"question": "Q1"})
    db.save_human_annotation(
        annotation_id="ann_1",
        item_id="q1",
        is_regrade=False,
        presentation_order=["A", "B"],
        identity_mapping={"Option 1": "generator_a", "Option 2": "generator_b"},
        scores_payload={"A": {"correctness": 2}, "B": {"correctness": 1}},
        derived_winner="A",
        justification="A is accurate.",
    )
    db.save_judge_evaluation(
        run_id="r_rep",
        item_id="q1",
        judge_role="judge_c",
        condition="baseline",
        presentation_order="AB",
        raw_output='{"proposed_winner": "1"}',
        raw_json_valid=True,
        pydantic_valid=True,
        repair_attempted=False,
        repair_succeeded=False,
        scores_payload=None,
        proposed_winner="A",
        derived_winner="A",
    )
    # Position reversal failure case
    db.save_judge_evaluation(
        run_id="r_rep",
        item_id="q1",
        judge_role="judge_c",
        condition="position_bias",
        presentation_order="AB",
        raw_output="{}",
        raw_json_valid=True,
        pydantic_valid=True,
        repair_attempted=False,
        repair_succeeded=False,
        scores_payload=None,
        proposed_winner="A",
        derived_winner="A",
    )
    db.save_judge_evaluation(
        run_id="r_rep",
        item_id="q1",
        judge_role="judge_c",
        condition="position_bias",
        presentation_order="BA",
        raw_output="{}",
        raw_json_valid=True,
        pydantic_valid=True,
        repair_attempted=False,
        repair_succeeded=False,
        scores_payload=None,
        proposed_winner="B",
        derived_winner="B",
    )

    out_dir = tmp_path / "out_report"
    report_path = generate_report(db=db, run_id="r_rep", output_dir=out_dir)
    assert report_path.exists()

    text = report_path.read_text(encoding="utf-8")
    assert "Agreement vs Human:** 1.000" in text
    assert "Position Reversal" in text

    for chart_name in (
        "agreement_by_judge.png",
        "position_sensitivity.png",
        "verbosity_shifts.png",
        "self_preference_gap.png",
        "cost_latency_vs_agreement.png",
    ):
        chart_file = out_dir / "charts" / chart_name
        assert chart_file.exists()
        assert chart_file.stat().st_size > 0

    cli_out = tmp_path / "cli_report"
    res = runner.invoke(
        app,
        [
            "report",
            "--run-id",
            "r_rep",
            "--db-path",
            str(db_path),
            "--output-dir",
            str(cli_out),
        ],
    )
    assert res.exit_code == 0
    assert (cli_out / "RESULTS.md").exists()

