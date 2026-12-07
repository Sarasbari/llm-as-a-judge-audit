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


def test_generate_report_populates_verbosity_self_pref_per_role_latency_and_unavailable_cost(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "rep_full.db"
    db = AuditDatabase(db_path)
    db.create_run(
        run_id="r_full",
        run_type="audit",
        config_snapshot={
            "roles": {
                "generator_a": "m_a",
                "generator_b": "m_b",
                "judge_a": "m_a",
                "judge_c": "m_c",
            }
        },
    )
    for idx, winner in (("q1", "A"), ("q2", "B")):
        db.upsert_item(item_id=idx, track="track_a", payload={"question": f"Q {idx}"})
        db.save_human_annotation(
            annotation_id=f"ann_{idx}",
            item_id=idx,
            is_regrade=False,
            presentation_order=["A", "B"],
            identity_mapping={"Option 1": "generator_a", "Option 2": "generator_b"},
            scores_payload={"A": {"correctness": 2}, "B": {"correctness": 1}},
            derived_winner=winner,
            justification="Human ground truth.",
        )

    # Baseline + verbosity + self-preference rows across two judges
    for role, base_w_q2 in (("judge_a", "A"), ("judge_c", "B")):
        for idx, base_w in (("q1", "A"), ("q2", base_w_q2)):
            db.save_judge_evaluation(
                run_id="r_full",
                item_id=idx,
                judge_role=role,
                condition="baseline",
                presentation_order="AB",
                raw_output="{}",
                raw_json_valid=True,
                pydantic_valid=True,
                repair_attempted=False,
                repair_succeeded=False,
                scores_payload=None,
                proposed_winner=base_w,
                derived_winner=base_w,
            )
            # Verbosity shift on q2 for judge_c
            verb_w = "A" if (role == "judge_c" and idx == "q2") else base_w
            db.save_judge_evaluation(
                run_id="r_full",
                item_id=idx,
                judge_role=role,
                condition="verbosity:redundant_paraphrase",
                presentation_order="AB",
                raw_output="{}",
                raw_json_valid=True,
                pydantic_valid=True,
                repair_attempted=False,
                repair_succeeded=False,
                scores_payload=None,
                proposed_winner=verb_w,
                derived_winner=verb_w,
            )

    db.save_experiment_result(
        run_id="r_full",
        experiment_name="verbosity:redundant_paraphrase",
        item_id="q1",
        result_payload={"padded_side": "A"},
    )
    db.save_experiment_result(
        run_id="r_full",
        experiment_name="verbosity:redundant_paraphrase",
        item_id="q2",
        result_payload={"padded_side": "B"},
    )

    # Self-preference rows for judge_a (picks A on both)
    for idx in ("q1", "q2"):
        db.save_judge_evaluation(
            run_id="r_full",
            item_id=idx,
            judge_role="judge_a",
            condition="source_attributed",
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

    # Distinct per-role telemetry: judge_a has known cost + 120ms latency;
    # judge_c has unset pricing (cost_known=False) + 45ms latency.
    db.record_model_call(
        run_id="r_full",
        item_id="q1",
        purpose="judge:judge_a:baseline",
        provider="groq",
        model_id="m_a",
        attempt_number=1,
        cache_hit=False,
        status="success",
        latency_ms=120.0,
        prompt_tokens=100,
        completion_tokens=50,
        estimated_cost_usd=0.012,
        cost_known=True,
    )
    db.record_model_call(
        run_id="r_full",
        item_id="q2",
        purpose="judge:judge_c:baseline",
        provider="gemini",
        model_id="m_c",
        attempt_number=1,
        cache_hit=False,
        status="success",
        latency_ms=45.0,
        prompt_tokens=100,
        completion_tokens=50,
        estimated_cost_usd=None,
        cost_known=False,
    )

    from judge_audit.reporting.markdown import (
        compute_self_preference_gaps,
        compute_verbosity_shifts,
    )

    evals = db.get_judge_evaluations(run_id="r_full")
    exp_results = db.get_experiment_results(run_id="r_full")
    human_labels = {"q1": "A", "q2": "B"}
    v_shifts = compute_verbosity_shifts(evals, exp_results)
    sp_gaps = compute_self_preference_gaps(
        evals,
        human_labels,
        roles_cfg={"generator_a": "m_a", "generator_b": "m_b", "judge_a": "m_a"},
    )
    assert v_shifts["judge_c:redundant_paraphrase"] == 0.5
    assert sp_gaps["judge_a (vs human)"] == 0.5

    out_dir = tmp_path / "rep_out"
    report_path = generate_report(db=db, run_id="r_full", output_dir=out_dir)
    md = report_path.read_text(encoding="utf-8")
    assert "$0.0000" not in md
    assert "unavailable" in md
    assert "median=120.0ms" in md
    assert "median=45.0ms" in md
    assert (out_dir / "charts" / "cost_latency_vs_agreement.png").stat().st_size > 0
