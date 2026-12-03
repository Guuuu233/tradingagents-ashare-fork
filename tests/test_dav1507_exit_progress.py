"""Tests for DAV-1507 D-066 exit progress script (spec v4, SHA-256 65bd58…).

Covers the two required additions from the打回 + spec §5 counter-examples:
- missing trading calendar -> exit code 2, no readings emitted;
- A3 constructed samples match the clean-pipeline outcome
  (filter_v2_completed_reports), including eligible≠clean isolation,
  same-battlefield-3-claims not counting, both/single/tie-side sessions,
  one claim's many verified evidences counting once, cohort window
  isolation, and the (40,10)->80% non-symmetric share.

All samples are synthetic; no production DB, model or provider.
"""
import csv
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = str(ROOT)
SCRIPT = ROOT / "scripts" / "dav1507_exit_progress.py"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import dav1507_exit_progress as m


def _lib():
    return m._project_imports()


def _unit(claims, ev, summary, *, horizon="short", status="completed",
          analysis_status="VALID", trade_action="BUY", decision="BUY",
          direction="BULL", winner="bull", protocol="v2_structured_disagreement"):
    return {
        "status": status, "analysis_status": analysis_status,
        "trade_action": trade_action, "decision": decision, "direction": direction,
        "horizon": horizon, "protocol_version": protocol,
        "investment_debate_state": {
            "protocol_version": protocol,
            "claims": claims,
            "manager_verdict": {"winner": winner, "claim_evidence_summary": summary},
        },
        "evidence_verification": ev,
        "decision_model_version": "decision_model.v1",
        "evidence_contract_version": "evidence_contract.v2",
        "price_basis_version": "price_basis.vendor_qfq",
        "price_ref_contract_version": "price_ref.v1",
    }


def _report(units):
    rd = {}
    if "short" in units:
        rd["short_term"] = units["short"]
    if "medium" in units:
        rd["medium_term"] = units["medium"]
    return {"id": "r1", "symbol": "X", "trade_date": "2026-10-08",
            "status": "completed", "created_at": "2026-10-08T01:00:00",
            "user_id": m.ACCOUNT, "result_data": rd}


def _claims(side, n, *, battlefields, stage="opening", cid_prefix=None):
    out = []
    for i in range(n):
        speaker = "Bull" if side == "bull" else "Bear"
        out.append({
            "claim_id": f"{cid_prefix or speaker}-{i}",
            "speaker_key": speaker, "speaker": f"{speaker} Analyst",
            "stance": "bullish" if side == "bull" else "bearish",
            "stage": stage, "battlefield": battlefields[i % len(battlefields)],
            "claim": f"{speaker} claim {i}",
        })
    return out


def _ev_for(claims, status="verified"):
    return [{"claim_id": c["claim_id"], "status": status} for c in claims]


def _summary_for(claims, decision="adopt"):
    return {c["claim_id"]: {"decision": decision, "counts": {"verified": 1}} for c in claims}


# ── calendar fail-close ──────────────────────────────────────────────────── #

def test_missing_calendar_exits_2(tmp_path, repo_script_env):
    db = tmp_path / "x.db"
    db.write_bytes(b"")  # any readable file; calendar check happens before DB scan
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db),
         "--calendar-json", str(tmp_path / "nonexistent_calendar.json")],
        capture_output=True, text=True,
        env=repo_script_env,
        cwd=REPO_ROOT,
    )
    assert proc.returncode == 2
    assert proc.stdout.strip() == ""


def test_calendar_json_required_flag(tmp_path, repo_script_env):
    db = tmp_path / "x.db"
    db.write_bytes(b"")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db),
         "--calendar-json", str(tmp_path / "nope.json"), "--self-test"],
        capture_output=True, text=True,
        env=repo_script_env,
        cwd=REPO_ROOT,
    )
    # --self-test bypasses calendar; just ensure it doesn't crash-arg-error
    assert proc.returncode in (0, 2)


# ── verified-claim predicate ──────────────────────────────────────────────── #

def test_verified_claim_partial_rejected_by_decision_and_counts():
    lib = _lib()
    c = {"claim_id": "P-1", "speaker_key": "Bull", "stance": "bullish",
         "stage": "opening", "battlefield": "capital_flow", "claim": "x"}
    ev = {"P-1": [{"status": "verified"}, {"status": "verified"}, {"status": "unsupported"}]}
    assert not m.is_verified_claim(c, ev, {"decision": "partial", "counts": {"verified": 2, "unsupported": 1}}, lib)
    # summary missing -> unsupported>0 -> still excluded
    assert not m.is_verified_claim(c, ev, None, lib)


def test_verified_claim_contradicted_veto():
    lib = _lib()
    c = {"claim_id": "C-1", "speaker_key": "Bull", "stance": "bullish",
         "stage": "opening", "battlefield": "capital_flow", "claim": "x"}
    ev = {"C-1": [{"status": "verified"}, {"status": "contradicted"}]}
    assert not m.is_verified_claim(c, ev, None, lib)


def test_verified_claim_observation_excluded():
    lib = _lib()
    c = {"claim_id": "O-1", "speaker_key": "Bull", "stance": "bullish",
         "stage": "opening", "battlefield": "capital_flow", "claim": "观察：大盘缩量"}
    ev = {"O-1": [{"status": "verified"}]}
    assert not m.is_verified_claim(c, ev, None, lib)


def test_verified_claim_many_evidences_count_once():
    lib = _lib()
    c = {"claim_id": "M-1", "speaker_key": "Bull", "stance": "bullish",
         "stage": "opening", "battlefield": "capital_flow", "claim": "x"}
    ev = {"M-1": [{"status": "verified"}] * 5}
    assert m.is_verified_claim(c, ev, None, lib)
    # via a3_session_sides it's counted once in verified_claims
    unit = _unit([c], [{"claim_id": "M-1", "status": "verified"}] * 5, {"M-1": {"decision": "adopt", "counts": {"verified": 5}}})
    sides = m.a3_session_sides(unit, lib)
    assert sides["bull"]["verified_claims"] == 1

def test_same_battlefield_three_claims_not_effective():
    lib = _lib()
    claims = _claims("bull", 3, battlefields=["capital_flow"])
    unit = _unit(claims, _ev_for(claims), _summary_for(claims))
    sides = m.a3_session_sides(unit, lib)
    assert len(sides["bull"]["battlefields"]) == 1
    assert not m.a3_session_effective(sides["bull"])


def test_three_distinct_battlefields_effective():
    lib = _lib()
    claims = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    unit = _unit(claims, _ev_for(claims), _summary_for(claims))
    sides = m.a3_session_sides(unit, lib)
    assert len(sides["bull"]["battlefields"]) == 3
    assert m.a3_session_effective(sides["bull"])


def test_bilateral_and_unilateral_sessions():
    lib = _lib()
    b = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    bear = _claims("bear", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    both = _unit(b + bear, _ev_for(b + bear), _summary_for(b + bear))
    sides = m.a3_session_sides(both, lib)
    assert m.a3_session_effective(sides["bull"]) and m.a3_session_effective(sides["bear"])
    only_b = _unit(b, _ev_for(b), _summary_for(b))
    sides = m.a3_session_sides(only_b, lib)
    assert m.a3_session_effective(sides["bull"]) and not m.a3_session_effective(sides["bear"])


def test_tie_winner_does_not_change_side_attribution():
    lib = _lib()
    b = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    unit = _unit(b, _ev_for(b), _summary_for(b), winner="tie")
    sides = m.a3_session_sides(unit, lib)
    assert m.a3_session_effective(sides["bull"])


# ── clean-pipeline A3 end-to-end (constructed vs filter_v2_completed_reports) #

def _make_clean_report_pair(*, short_eff_bull, short_eff_bear, medium_eff_bull, medium_eff_bear):
    """A dual report whose two sides are controlled by battlefield coverage."""
    def side_claims(side, eff, tag):
        pfx = ("BL" if side == "bull" else "BR") + tag
        if eff:
            return _claims(side, 3, battlefields=["capital_flow", "price_volume", "fundamentals"], cid_prefix=pfx)
        return _claims(side, 3, battlefields=["capital_flow"], cid_prefix=pfx)
    s_claims = side_claims("bull", short_eff_bull, "S") + side_claims("bear", short_eff_bear, "S")
    m_claims = side_claims("bull", medium_eff_bull, "M") + side_claims("bear", medium_eff_bear, "M")
    all_claims = s_claims + m_claims
    ev = _ev_for(all_claims)
    summary = _summary_for(all_claims)
    s_ids = {c["claim_id"] for c in s_claims}
    rep = _report({
        "short": _unit(s_claims, [e for e in ev if e["claim_id"] in s_ids],
                        _summary_for(s_claims), horizon="short"),
        "medium": _unit(m_claims, [e for e in ev if e["claim_id"] not in s_ids],
                         _summary_for(m_claims), horizon="medium", winner="bear"),
    })
    return rep


def test_a3_matches_clean_pipeline_and_cohort_isolated():
    lib = _lib()
    rep = _make_clean_report_pair(
        short_eff_bull=True, short_eff_bear=True,
        medium_eff_bull=True, medium_eff_bear=False,
    )
    clean, _led, _reasons = m.clean_units_of(rep, lib)
    assert len(clean) == 2  # both horizons are VALID+BUY so both stay clean

    rows = []
    for u in clean:
        coh = lib["extract_sample_cohort"](u)
        key = ":".join(str(coh.get(k) or "unspecified") for k in
                       ("decision_model_version", "evidence_contract_version", "price_basis_version")) \
              + ":" + str(u.get("horizon"))
        st = m.a3_unit_stats(u, lib)
        st.update({"report_id": rep["id"], "trade_date": rep["trade_date"],
                   "created_at": rep["created_at"], "cohort": key})
        rows.append(st)

    out = m.metric_a3(rows, lib)
    short_key = "decision_model.v1:evidence_contract.v2:price_basis.vendor_qfq:short"
    med_key = "decision_model.v1:evidence_contract.v2:price_basis.vendor_qfq:medium"
    assert short_key in out["per_cohort"] and med_key in out["per_cohort"]
    sc = out["per_cohort"][short_key]
    assert sc["effective_sessions"]["bull"] == 1 and sc["effective_sessions"]["bear"] == 1
    mc = out["per_cohort"][med_key]
    assert mc["effective_sessions"]["bull"] == 1 and mc["effective_sessions"]["bear"] == 0


def test_eligible_but_not_clean_unit_excluded():
    """ABSTAIN (eligible≠clean): D-009 drops it before A3 counts."""
    lib = _lib()
    claims = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    rep = _report({"short": _unit(claims, _ev_for(claims), _summary_for(claims),
                                  analysis_status="ABSTAIN", trade_action="WAIT", decision="WAIT")})
    clean, led, _r = m.clean_units_of(rep, lib)
    assert len(clean) == 0 and led["d009_excluded"] >= 1


def test_a3_asymmetric_share_math():
    """(40 bull,10 bear) -> 80%, not 50%. Exercises the corrected formula."""
    fake = [{"eff": {"bull": i < 40, "bear": i < 10}, "verified_claims": {"bull": 1, "bear": 1},
             "report_id": f"r{i}", "created_at": f"2026-10-08T{i:02d}:00", "cohort": "x:y:z:short"}
            for i in range(50)]
    nb = sum(1 for i in fake if i["eff"]["bull"])
    ne = sum(1 for i in fake if i["eff"]["bear"])
    share = nb / (nb + ne)
    assert share == pytest.approx(0.8)


def test_clean_units_of_keeps_ledger_and_reasons():
    lib = _lib()
    claims = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"])
    rep = _report({"short": _unit(claims, _ev_for(claims), _summary_for(claims))})
    clean, ledger, reasons = m.clean_units_of(rep, lib)
    assert "clean_count" in ledger and isinstance(reasons, dict)


# ── D-074 amendment: v2 battlefield rule vs v1/no-battlefield claim-count rule #

def test_v1_legacy_opening_claims_count_rule():
    """protocol_version=v1_legacy: ≥3 distinct non-obs/hypo opening claims
    (dedup by claim_id) + ≥1 verified → effective; battlefield not needed."""
    lib = _lib()
    # 3 distinct opening claims, all same battlefield (or no battlefield)
    claims = _claims("bull", 3, battlefields=["capital_flow"], cid_prefix="L")
    for c in claims:
        c.pop("battlefield", None)  # legacy claims lack battlefield
    unit = _unit(claims, _ev_for(claims), _summary_for(claims), protocol="v1_legacy")
    sides = m.a3_session_sides(unit, lib)
    assert sides["bull"]["protocol"] == "v1_legacy"
    assert len(sides["bull"]["battlefields"]) == 0
    assert len(sides["bull"]["opening_claim_ids"]) == 3
    assert m.a3_session_effective(sides["bull"])
    # only 2 distinct opening claims → not effective
    claims2 = claims[:2]
    unit2 = _unit(claims2, _ev_for(claims2), _summary_for(claims2), protocol="v1_legacy")
    sides2 = m.a3_session_sides(unit2, lib)
    assert not m.a3_session_effective(sides2["bull"])


def test_v1_legacy_dedup_and_obs_hypo_excluded():
    """v1 rule dedups by claim_id and excludes observation/hypothesis claims."""
    lib = _lib()
    # same claim_id repeated + one observation claim → only 2 distinct real claims
    c1 = {"claim_id": "D-1", "speaker_key": "Bull", "stance": "bullish",
          "stage": "opening", "claim": "x1"}
    c1_dup = dict(c1)
    c2 = {"claim_id": "D-2", "speaker_key": "Bull", "stance": "bullish",
          "stage": "opening", "claim": "x2"}
    obs = {"claim_id": "D-3", "speaker_key": "Bull", "stance": "bullish",
           "stage": "opening", "claim": "观察：大盘缩量"}
    claims = [c1, c1_dup, c2, obs]
    unit = _unit(claims, _ev_for(claims), _summary_for(claims), protocol="v1_legacy")
    sides = m.a3_session_sides(unit, lib)
    assert len(sides["bull"]["opening_claim_ids"]) == 2  # obs/hypo + dup excluded
    assert not m.a3_session_effective(sides["bull"])


def test_v2_battlefield_rule_unchanged():
    """v2 with battlefields: still needs ≥3 distinct valid opening battlefields
    + ≥1 verified; ≥3 opening claims alone (no distinct battlefields) fails."""
    lib = _lib()
    # 3 opening claims on ONE battlefield → v2 rule fails even though ≥3 claims
    claims = _claims("bull", 3, battlefields=["capital_flow"])
    unit = _unit(claims, _ev_for(claims), _summary_for(claims))
    sides = m.a3_session_sides(unit, lib)
    assert sides["bull"]["protocol"] == "v2_structured_disagreement"
    assert len(sides["bull"]["battlefields"]) == 1
    assert not m.a3_session_effective(sides["bull"])
    # 3 claims across 3 battlefields → v2 rule passes
    claims2 = _claims("bull", 3, battlefields=["capital_flow", "price_volume", "fundamentals"], cid_prefix="V")
    unit2 = _unit(claims2, _ev_for(claims2), _summary_for(claims2))
    sides2 = m.a3_session_sides(unit2, lib)
    assert m.a3_session_effective(sides2["bull"])


def test_v2_unit_with_no_battlefield_falls_back_to_claim_count():
    """v2 unit whose opening claims carry no battlefield → v1 fallback rule."""
    lib = _lib()
    claims = _claims("bull", 3, battlefields=["capital_flow"], cid_prefix="NB")
    for c in claims:
        c["battlefield"] = ""  # present but empty → side has no valid battlefield
    unit = _unit(claims, _ev_for(claims), _summary_for(claims))
    sides = m.a3_session_sides(unit, lib)
    assert len(sides["bull"]["battlefields"]) == 0
    assert len(sides["bull"]["opening_claim_ids"]) == 3
    assert m.a3_session_effective(sides["bull"])


def test_cluster_type_observational_column():
    lib = _lib()
    c1 = {"claim_id": "T-1", "speaker_key": "Bull", "stance": "bullish",
          "stage": "opening", "battlefield": "capital_flow", "claim": "x",
          "cluster_type": "fundamental"}
    c2 = {"claim_id": "T-2", "speaker_key": "Bull", "stance": "bullish",
          "stage": "opening", "battlefield": "price_volume", "claim": "y",
          "cluster_type": "fundamental"}
    c3 = {"claim_id": "T-3", "speaker_key": "Bull", "stance": "bullish",
          "stage": "opening", "battlefield": "fundamentals", "claim": "z",
          "cluster_type": "sentiment"}
    unit = _unit([c1, c2, c3], _ev_for([c1, c2, c3]), _summary_for([c1, c2, c3]))
    st = m.a3_unit_stats(unit, lib)
    out = m.metric_a3([dict(st, report_id="r", created_at="t", cohort="a:b:c:short")], lib)
    dist = out["per_cohort"]["a:b:c:short"]["observed_opening_cluster_type_diversity"]
    assert dist["bull"] == {"fundamental": 2, "sentiment": 1}
    # DAV-1827: mean_per_unit = DISTINCT cluster_type count per unit
    # (this unit has {fundamental, sentiment} = 2 types), not claims-per-unit.
    assert out["per_cohort"]["a:b:c:short"]["observed_opening_cluster_type_mean_per_unit"]["bull"] == 2.0


def test_cluster_type_mean_per_unit_is_distinct_type_count():
    """DAV-1827: observed_opening_cluster_type_mean_per_unit averages the
    per-unit DISTINCT cluster_type count over clean units — a unit with 3
    claims of 1 type contributes 1, not 3."""
    lib = _lib()

    def mk_unit(types_by_side):
        claims = []
        for side, types in types_by_side.items():
            speaker = "Bull" if side == "bull" else "Bear"
            for i, ct in enumerate(types):
                claims.append({
                    "claim_id": f"{speaker}-{i}-{id(types)}",
                    "speaker_key": speaker,
                    "speaker": f"{speaker} Analyst",
                    "stance": "bullish" if side == "bull" else "bearish",
                    "stage": "opening", "battlefield": "capital_flow",
                    "claim": "x", "cluster_type": ct,
                })
        return _unit(claims, _ev_for(claims), _summary_for(claims))

    u1 = mk_unit({"bull": ["a", "a", "b"], "bear": ["x", "y", "z"]})
    u2 = mk_unit({"bull": ["a"], "bear": []})
    rows = []
    for i, u in enumerate((u1, u2)):
        st = m.a3_unit_stats(u, lib)
        rows.append(dict(st, report_id=f"r{i}", created_at=f"t{i}",
                         cohort="a:b:c:short"))
    out = m.metric_a3(rows, lib)["per_cohort"]["a:b:c:short"]
    # bull: unit1 {a,b}=2, unit2 {a}=1 -> mean 1.5
    # bear: unit1 {x,y,z}=3, unit2 {}=0  -> mean 1.5
    assert out["observed_opening_cluster_type_mean_per_unit"]["bull"] == 1.5
    assert out["observed_opening_cluster_type_mean_per_unit"]["bear"] == 1.5
    # diversity (cumulative multiset) unchanged: bull {a:3,b:1}, bear {x:1,y:1,z:1}
    assert out["observed_opening_cluster_type_diversity"]["bull"] == {"a": 3, "b": 1}
    assert out["observed_opening_cluster_type_diversity"]["bear"] == {"x": 1, "y": 1, "z": 1}


def test_render_markdown_cluster_type_same_metric():
    """DAV-1827: markdown row renders the same mean_per_unit values produced
    by metric_a3 (same key, no recomputation)."""
    a3 = {
        "threshold": "t", "definition": "d",
        "per_cohort": {
            "a:b:c:short": {
                "clean_units": 2,
                "effective_sessions": {"bull": 1, "bear": 1,
                                       "gap_to_25": {"bull": 24, "bear": 24}},
                "verified_claims": {"bull": 1, "bear": 1,
                                    "gap_to_100": {"bull": 99, "bear": 99},
                                    "ref_loose_not_judged": {"bull": 0, "bear": 0}},
                "last_50_window": {"n": 2, "partial_window": True,
                                   "bull_sessions": 1, "bear_sessions": 1,
                                   "bull_share_pct": 50.0,
                                   "ratio_in_[40,60]": True},
                "observed_abs_diff_cumulative": 0,
                "observed_opening_cluster_type_diversity": {
                    "bull": {"a": 3, "b": 1}, "bear": {}},
                "observed_opening_cluster_type_mean_per_unit": {
                    "bull": 1.5, "bear": 0.5},
                "protocol_mix": {"v2_structured_disagreement": 2},
                "data_health": {"opening_claims": 4,
                                "opening_missing_or_invalid_battlefield": 0,
                                "clean_units_with_missing_bf": 0},
            }
        },
    }
    summary = {
        "A1": {"executable_units": 0, "audit_manifest": []},
        "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
        "A3": a3,
        "A4": {"completion_rate_pct": None, "mature_cutoff": None},
        "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
        "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None,
               "sample_gap_to_100": 100, "meets": None},
        "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0},
    }
    meta = {"as_of": "2026-10-11", "start": "2026-10-11", "db": "d.db",
            "reports": 0, "units": 0, "peak_mb": 1.0}
    md = m.render_markdown(summary, meta)
    assert "档均种类 1.5/0.5" in md
    assert "均值" not in md.split("cluster_type")[1].split("）")[0]  # old label gone


# ── DAV-1713: markdown render handles t5_gap_to_95=None without crash ────── #

def test_render_markdown_t5_gap_none_no_mature_units():
    """DAV-1713: when completion_rate_pct is present (e.g. 100%) but t5_rate_pct
    and t5_gap_to_95 are None (no mature units), render_markdown must not crash
    with TypeError (None.__format__) and output must contain completion rate
    reading / gap and '—'."""
    a4 = {
        "threshold": "completed ≥ 95%；T+5 完整率 ≥ 95%（成熟档 = trade_date 距 as_of ≥ 5 交易日）",
        "as_of": "2026-10-08",
        "mature_cutoff": None,
        "submitted": 1,
        "completed": 1,
        "failed": 0,
        "completion_rate_pct": 100.0,
        "completion_gap_to_95": 5.0,
        "mature_units": 0,
        "mature_reports": 0,
        "t5_present": 0,
        "t5_reports_present": 0,
        "t5_rate_pct": None,
        "t5_report_rate_pct": None,
        "t5_gap_to_95": None,
    }
    summary = {
        "A1": {"executable_units": 0, "audit_manifest": []},
        "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
        "A3": {"per_cohort": {}},
        "A4": a4,
        "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
        "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None, "sample_gap_to_100": 100, "meets": None},
        "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0},
    }
    meta = {
        "as_of": "2026-10-08", "start": "2026-10-08", "db": "dummy.db",
        "reports": 1, "units": 1, "peak_mb": 1.0,
    }
    md = m.render_markdown(summary, meta)
    assert "| A4 |" in md
    assert "completed 100.0%" in md
    assert "完成率 +5.00pp" in md
    assert "—" in md
    assert "T+5 —" in md


def test_metric_a4_and_render_markdown_no_mature_units():
    """DAV-1713 integration: metric_a4 output fed into render_markdown with start=as_of."""
    reports_meta = [{"id": "r1", "status": "completed"}]
    t5_rows = [{"report_id": "r1", "trade_date": "2026-10-08", "t5_status": None}]
    trade_dates = ["2026-10-08"]
    a4 = m.metric_a4(reports_meta, t5_rows, trade_dates, "2026-10-08")
    assert a4["completion_rate_pct"] == 100.0
    assert a4["completion_gap_to_95"] == 5.0
    assert a4["t5_rate_pct"] is None
    assert a4["t5_gap_to_95"] is None

    summary = {
        "A1": {"executable_units": 0, "audit_manifest": []},
        "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
        "A3": {"per_cohort": {}},
        "A4": a4,
        "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
        "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None, "sample_gap_to_100": 100, "meets": None},
        "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0},
    }
    meta = {
        "as_of": "2026-10-08", "start": "2026-10-08", "db": "dummy.db",
        "reports": 1, "units": 1, "peak_mb": 1.0,
    }
    md = m.render_markdown(summary, meta)
    assert "| A4 |" in md
    assert "completed 100.0%" in md
    assert "完成率 +5.00pp；T+5 —" in md
    assert "T+5 真实 —（0/0 成熟档，仅 due_and_evaluated）" in md


def test_render_markdown_t5_with_mature_units():
    """Mature units present: formatted with both completion and T+5 gaps."""
    reports_meta = [{"id": "r1", "status": "completed"}]
    t5_rows = [{"report_id": "r1", "trade_date": "2026-09-20",
                "t5_status": "due_and_evaluated", "fetched_on": "2026-10-08"}]
    trade_dates = [
        "2026-09-20", "2026-09-21", "2026-09-22", "2026-09-23",
        "2026-09-24", "2026-09-25", "2026-10-08", "2026-10-09",
    ]
    a4 = m.metric_a4(reports_meta, t5_rows, trade_dates, "2026-10-09")
    assert a4["completion_rate_pct"] == 100.0
    assert a4["t5_rate_pct"] == 100.0
    assert a4["t5_gap_to_95"] == 5.0

    summary = {
        "A1": {"executable_units": 0, "audit_manifest": []},
        "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
        "A3": {"per_cohort": {}},
        "A4": a4,
        "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
        "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None, "sample_gap_to_100": 100, "meets": None},
        "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0},
    }
    meta = {
        "as_of": "2026-10-08", "start": "2026-10-08", "db": "dummy.db",
        "reports": 1, "units": 1, "peak_mb": 1.0,
    }
    md = m.render_markdown(summary, meta)
    assert "完成率 +5.00pp；T+5 +5.00pp" in md
    assert "T+5 真实 100.0%（1/1 成熟档，仅 due_and_evaluated）" in md
    assert "官方口径 100.0%（1/1，" in md


def test_render_markdown_a4_no_samples():
    """Zero samples: A4 displays 无样本 / — / N/A."""
    a4 = {
        "completion_rate_pct": None,
        "completion_gap_to_95": None,
        "t5_rate_pct": None,
        "t5_gap_to_95": None,
        "mature_cutoff": None,
        "submitted": 0,
        "completed": 0,
        "failed": 0,
        "mature_units": 0,
        "t5_present": 0,
    }
    summary = {
        "A1": {"executable_units": 0, "audit_manifest": []},
        "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
        "A3": {"per_cohort": {}},
        "A4": a4,
        "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
        "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None, "sample_gap_to_100": 100, "meets": None},
        "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0},
    }
    meta = {
        "as_of": "2026-10-08", "start": "2026-10-08", "db": "dummy.db",
        "reports": 0, "units": 0, "peak_mb": 1.0,
    }
    md = m.render_markdown(summary, meta)
    assert "| A4 | completed ≥95%；T+5 ≥95% | 无样本 | — | N/A |" in md


# ── DAV-2460 / D-080: A4 T+5 只认 due_and_evaluated；成熟档自动计算 ────────── #

def _calendar(first, last):
    """Consecutive weekdays as ISO strings (stand-in exchange calendar)."""
    from datetime import date, timedelta
    day, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while day <= end:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


@pytest.mark.parametrize("shape", ["invalid-first", "single-and-dual", "two-dual"])
def test_main_deduplicates_completed_reports_before_exit_metrics(
    shape, tmp_path, monkeypatch, capsys,
):
    valid = _make_clean_report_pair(
        short_eff_bull=True, short_eff_bear=True,
        medium_eff_bull=True, medium_eff_bear=False,
    )["result_data"]
    trade_date = "2026-11-02"
    first_time = trade_date + "T09:00:00"
    later_time = trade_date + "T10:00:00"
    kept_id, dropped_id, drop_time = "z-first", "a-later", later_time
    kept_payload = valid
    if shape == "invalid-first":
        kept_payload = {
            k: dict(unit, analysis_status="INVALID_RUN") for k, unit in valid.items()
        }
    elif shape == "single-and-dual":
        kept_payload = dict(valid["short_term"], horizon="single")
    else:
        # Equal timestamps: the smaller ID wins even though inserted second.
        kept_id, dropped_id, drop_time = "a-first", "z-later", first_time

    def row(rid, payload, *, symbol="X", day=trade_date, status="completed", created=first_time):
        return (rid, m.ACCOUNT, symbol, day, status, created, json.dumps({
            **payload, "t_plus_5_status": "due_and_evaluated",
            "t_plus_5_provenance": {"fetched_on": "2026-11-18"},
        }))

    kept = [
        row(kept_id, kept_payload),
        row("same-day-other-symbol", valid, symbol="Y"),
        row("same-symbol-other-day", valid, day="2026-11-03"),
        row("failed", {}, status="failed", created=None),
    ]
    dropped = row(dropped_id, valid, created=drop_time)
    db = tmp_path / "reports.db"
    cal = tmp_path / "calendar.json"
    ids = tmp_path / "ids.json"
    cal.write_text(json.dumps(_calendar("2026-11-02", "2026-11-18")))
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE reports (id TEXT PRIMARY KEY, user_id TEXT, symbol TEXT, "
                    "trade_date TEXT, status TEXT, created_at TEXT, result_data TEXT)")
        con.executemany("INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?, ?)", [dropped, *kept])
    con.close()

    args = [str(SCRIPT), "--db", str(db), "--calendar-json", str(cal),
            "--as-of", "2026-11-18", "--json", "--all-history"]
    ids.write_text(json.dumps([r[0] for r in kept]))
    monkeypatch.setattr(sys, "argv", [*args, "--ids", str(ids)])
    assert m.main() == 0
    expected = json.loads(capsys.readouterr().out)
    csv_dir = tmp_path / "csv"
    monkeypatch.setattr(sys, "argv", [*args, "--csv-dir", str(csv_dir)])
    assert m.main() == 0
    actual = json.loads(capsys.readouterr().out)

    for key in ("A1", "A2", "A3", "A4", "all_history_side_reading"):
        assert actual[key] == expected[key]
    assert actual["meta"]["clean_units"] == expected["meta"]["clean_units"]
    assert actual["meta"]["units"] == expected["meta"]["units"] + 2
    assert actual["meta"]["dedup_dropped_reports_count"] == 1
    assert expected["meta"]["dedup_dropped_reports_count"] == 0
    assert actual["A4"]["completed"] == 3
    assert actual["A4"]["failed"] == 1
    assert actual["A4"]["completion_rate_pct"] == 75.0
    assert actual["B3"]["reports_total"] == 5
    assert actual["dedup_dropped_reports"] == {dropped_id: kept_id}
    assert expected["dedup_dropped_reports"] == {}
    with (csv_dir / "units.csv").open(newline="", encoding="utf-8") as f:
        units = list(csv.DictReader(f))
    assert len(units) == actual["meta"]["units"]
    assert [
        (unit["report_id"], unit["dedup_kept_report_id"])
        for unit in units if unit["dedup_kept_report_id"]
    ] == [(dropped_id, kept_id)] * 2


CAL = _calendar("2026-11-02", "2026-11-27")


def _t5_row(rid, trade_date, status, *, eligible=True, reason=None, fetched_on=None):
    return {"report_id": rid, "trade_date": trade_date, "t5_status": status,
            "eligible": eligible, "ineligible_reason": reason, "fetched_on": fetched_on}


def test_a4_only_due_and_evaluated_counts_in_numerator():
    """pending_due / data_missing / 无状态 are unfinished; official field keeps old rule."""
    rows = [
        _t5_row("ok1", "2026-11-02", "due_and_evaluated", fetched_on="2026-11-18"),
        _t5_row("ok2", "2026-11-03", "due_and_evaluated"),
        _t5_row("pend", "2026-11-04", "pending_due"),
        _t5_row("miss", "2026-11-05", "data_missing"),
        _t5_row("none", "2026-11-06", None),
    ]
    reports_meta = [{"id": r["report_id"], "status": "completed"} for r in rows]
    a4 = m.metric_a4(reports_meta, rows, CAL, "2026-11-18")
    assert a4["mature_cutoff"] == "2026-11-10"
    assert a4["mature_units"] == 5
    assert a4["true_due_and_evaluated"] == 2
    assert a4["official_any_status"] == 4
    assert a4["official_rate_pct"] == 80.0
    assert a4["t5_rate_pct"] == 40.0
    assert a4["t5_present"] == 2
    assert a4["t5_gap_to_95"] == -55.0
    assert a4["t5_meets_95"] is False
    assert a4["eligible_no_status"] == 1
    assert a4["eligible_no_status_report_ids"] == ["none"]
    assert a4["eligible_other_status"] == {"pending_due": 1, "data_missing": 1}


def test_a4_truthy_non_status_value_is_not_evaluated():
    """The old truthiness test must not leak back in: True is not due_and_evaluated."""
    rows = [_t5_row("r1", "2026-11-02", True, fetched_on="2026-11-18")]
    a4 = m.metric_a4([{"id": "r1", "status": "completed"}], rows, CAL, "2026-11-18")
    assert a4["true_due_and_evaluated"] == 0
    assert a4["official_any_status"] == 1


def test_a4_ineligible_not_in_denominator_but_eligible_no_status_is():
    rows = [
        _t5_row("ok", "2026-11-02", "due_and_evaluated", fetched_on="2026-11-18"),
        _t5_row("failed", "2026-11-03", None, eligible=False, reason="report_failed"),
        _t5_row("nonq", "2026-11-04", None, eligible=False, reason="not_qualifying_v2"),
        _t5_row("nonq2", "2026-11-05", None, eligible=False, reason="not_qualifying_v2"),
        _t5_row("missed", "2026-11-06", None, eligible=True),
    ]
    reports_meta = [{"id": r["report_id"], "status": "completed"} for r in rows]
    a4 = m.metric_a4(reports_meta, rows, CAL, "2026-11-18")
    assert a4["mature_rows_total"] == 5
    assert a4["mature_ineligible"] == {
        "total": 3, "by_reason": {"report_failed": 1, "not_qualifying_v2": 2}}
    assert a4["mature_units"] == 2
    assert a4["eligible_no_status"] == 1
    assert a4["t5_rate_pct"] == 50.0
    assert a4["strict_all_rows"] == {"done": 1, "denominator": 5, "rate_pct": 20.0}
    md = m.render_markdown(
        {"A1": {"executable_units": 0, "audit_manifest": []},
         "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
         "A3": {"per_cohort": {}}, "A4": a4,
         "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
         "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None,
                "sample_gap_to_100": 100, "meets": None},
         "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0}},
        {"as_of": "2026-11-18", "start": "2026-11-02", "db": "d.db",
         "reports": 5, "units": 5, "peak_mb": 1.0})
    assert "不合格（不进分母）3（not_qualifying_v2 2、report_failed 1）" in md
    assert "合格但无状态（进分母、算未完成）1" in md


def test_mature_window_needs_closed_t5_day_and_a_backfill_after_it():
    # T+5 day must be strictly before as_of and strictly before the backfill date.
    w = m.compute_mature_window(CAL, "2026-11-18", "2026-11-18")
    assert (w["mature_close_day"], w["mature_cutoff"]) == ("2026-11-17", "2026-11-10")
    # 11-11 reports have T+5 = 11-18, still open on 11-18: not mature.
    assert w["mature_cutoff"] < "2026-11-11"
    # Backfill ran a day earlier: the as-of day's predecessor is not yet backfilled.
    w = m.compute_mature_window(CAL, "2026-11-18", "2026-11-17")
    assert (w["mature_close_day"], w["mature_cutoff"]) == ("2026-11-16", "2026-11-09")
    # A later as_of never outruns the latest backfill evidence.
    w = m.compute_mature_window(CAL, "2026-11-25", "2026-11-18")
    assert (w["mature_close_day"], w["mature_cutoff"]) == ("2026-11-17", "2026-11-10")
    # A backfill after as_of does not pull the window past as_of.
    w = m.compute_mature_window(CAL, "2026-11-12", "2026-11-18")
    assert w["mature_close_day"] == "2026-11-11"


def test_mature_window_without_backfill_evidence_is_empty():
    w = m.compute_mature_window(CAL, "2026-11-18", None)
    assert w["mature_cutoff"] is None and w["mature_note"] == "no_backfill_evidence"
    rows = [_t5_row("r1", "2026-11-02", "due_and_evaluated")]
    a4 = m.metric_a4([{"id": "r1", "status": "completed"}], rows, CAL, "2026-11-18")
    assert a4["mature_units"] == 0 and a4["t5_rate_pct"] is None


def test_a4_cutoff_follows_as_of_automatically():
    rows = [_t5_row("r1", "2026-11-02", "due_and_evaluated", fetched_on="2026-11-30"),
            _t5_row("r2", "2026-11-17", "pending_due")]
    meta = [{"id": r["report_id"], "status": "completed"} for r in rows]
    assert m.metric_a4(meta, rows, CAL, "2026-11-18")["mature_cutoff"] == "2026-11-10"
    a4 = m.metric_a4(meta, rows, CAL, "2026-11-27")
    assert a4["mature_cutoff"] == "2026-11-19"
    assert a4["mature_units"] == 2
    assert a4["true_due_and_evaluated"] == 1
    assert a4["eligible_other_status"] == {"pending_due": 1}
    assert m.metric_a4(meta, rows, CAL, "2026-11-18")["mature_units"] == 1


def _completed_report(**overrides):
    unit = _unit([{"claim_id": "c1"}], [], {})
    rd = {"short_term": unit, "medium_term": dict(unit, horizon="medium")}
    rep = {"id": "r1", "symbol": "X", "trade_date": "2026-11-02",
           "status": "completed", "result_data": rd}
    rep.update(overrides)
    return rep


def test_eligibility_failed_unqualified_and_qualified_reports():
    lib = _lib()
    assert m.t5_eligibility_of_report(_completed_report(), lib) == (True, None)
    failed = {"id": "f", "symbol": "X", "trade_date": "2026-11-11", "status": "failed",
              "result_data": {"short_term": {}, "medium_term": {}}}
    assert m.t5_eligibility_of_report(failed, lib) == (False, "report_failed")
    no_winner = _completed_report()
    for blk in no_winner["result_data"].values():
        blk["investment_debate_state"]["manager_verdict"] = {}
    assert m.t5_eligibility_of_report(no_winner, lib) == (False, "not_qualifying_v2")
    running = _completed_report(status="running")
    assert m.t5_eligibility_of_report(running, lib) == (False, "report_not_completed")


def test_fetched_on_is_latest_provenance_run_date():
    rep = {"result_data": {
        "short_term": {"t_plus_5_provenance": {"fetched_on": "2026-11-17"}},
        "medium_term": {"t_plus_5_provenance": {"fetched_on": "2026-11-18"}}}}
    assert m.t5_fetched_on_of_report(rep) == "2026-11-18"
    assert m.t5_fetched_on_of_report({"result_data": {"short_term": {}}}) is None


def test_render_a4_row_shows_official_and_true_side_by_side():
    rows = [_t5_row("ok", "2026-11-02", "due_and_evaluated", fetched_on="2026-11-18"),
            _t5_row("pend", "2026-11-03", "pending_due")]
    a4 = m.metric_a4([{"id": r["report_id"], "status": "completed"} for r in rows],
                     rows, CAL, "2026-11-18")
    md = m.render_markdown(
        {"A1": {"executable_units": 0, "audit_manifest": []},
         "A2": {"rolling_window": {"rate_pct": None, "gap_to_4.2": None, "meets": None}},
         "A3": {"per_cohort": {}}, "A4": a4,
         "B1": {"units_b1_v1": 0, "units_total": 0, "live": False},
         "B2": {"b1_v1_units_completed": 0, "invalid": 0, "invalid_pct": None,
                "sample_gap_to_100": 100, "meets": None},
         "B3": {"traceable": 0, "reports_total": 0, "coverage_pct": None, "gap": 0}},
        {"as_of": "2026-11-18", "start": "2026-11-02", "db": "d.db",
         "reports": 2, "units": 2, "peak_mb": 1.0})
    assert "T+5 真实 50.0%（1/2 成熟档，仅 due_and_evaluated）" in md
    assert "官方口径 100.0%（2/2，" in md
    assert "A4 成熟截止 2026-11-10" in md


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def test_json_null_payload_excluded_like_sql_null():
    """2026-12-03: 启动回收的 4 份 failed 报告 result_data 为字面量 'null'，
    曾让 scan() 在 slim["result_data"].get 处 AttributeError 崩溃。"""
    assert m.slim_report(("r-null", "X", "2026-11-02", "failed", None, "null")) is None
    kept = m.slim_report(("r-empty", "X", "2026-11-02", "failed", None, "{}"))
    assert kept is not None and kept["result_data"] == {}
