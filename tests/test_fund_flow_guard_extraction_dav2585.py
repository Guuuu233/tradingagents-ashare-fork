"""DAV-2585 attribution regressions for the 2026-12-25 mismatch samples.

Covers:
1. ``b1ef3bd1`` (688981.SH): market/board subject (科创板/创业板/北交所/主板)
   acting as the direct fund-flow subject must not be extracted as the
   target stock's ``r0_net``, while descriptive uses ("作为科创板最大权重股",
   "领跑科创板") and explicit target-stock clauses still undergo validation.
2. ``f1157e5f`` (600309.SH): day-over-day delta phrases ("较前日扩大约/收窄约
   X 亿元") in remarks or prose must not be extracted as the day's or prior
   day's absolute ``r0_net``, while "较前日收窄至/扩大至 X 亿元" and explicit
   daily/dated/cumulative errors are still blocked.
"""

import pytest

from tradingagents.dataflows.fund_flow_evidence import (
    _extract_model_mentions,
    validate_model_summary,
)

_SOURCE = "eastmoney_direct"


def _record(symbol, date, value, field="r0_net", source=_SOURCE):
    return {
        "source": source,
        "symbol": symbol,
        "date": date,
        "status": "available",
        "period_kind": "historical_daily",
        "time_window": "1d",
        "field": field,
        "value": value,
        "unit": "亿元",
    }


def _records(symbol, series):
    return [_record(symbol, date, value) for date, value in series]


def _validate(text, *, symbol, as_of, series):
    return validate_model_summary(
        _records(symbol, series),
        text,
        window_days=1,
        selected_field="r0_net",
        selected_source=_SOURCE,
        requested_as_of=as_of,
        symbol=symbol,
    )


_S_688981 = [
    ("2026-12-21", "-4.02601424"),
    ("2026-12-22", "-3.66052128"),
    ("2026-12-23", "-1.84877056"),
    ("2026-12-24", "3.31761392"),
    ("2026-12-25", "5.15379312"),
]

_S_600309 = [
    ("2026-12-21", "-0.54794335"),
    ("2026-12-22", "-0.60270412"),
    ("2026-12-23", "-0.32780305"),
    ("2026-12-24", "-1.36203202"),
    ("2026-12-25", "-0.91060147"),
]


# ---------------------------------------------------------------------------
# 1. b1ef3bd1 (688981.SH): market/board subject 「科创板」
# ---------------------------------------------------------------------------


def test_b1ef3bd1_star_market_board_outflow_not_extracted_as_stock():
    text = (
        "- 科创板主力资金净流出 `20.37亿元`；两融余额三连降，杠杆资金大幅减仓25股；"
        "中芯国际个股主力净流入并逆势收涨。\n"
        "- 2026-12-25 中芯国际（688981.SH）主力净流入 5.15379312 亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="688981.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    assert "-20.37" not in r0_values
    assert "20.37" not in r0_values

    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] == "matched"
    assert not result["hard_guard"]["blocked"]


@pytest.mark.parametrize(
    "line",
    [
        "科创板主力资金净流出 20.37 亿元。",
        "科创板整体净流出 20.37 亿元。",
        "科创板今日主力净流出 20.37 亿元。",
        "创业板主力资金净流出 15.20 亿元。",
        "北交所主力净流入 3.10 亿元。",
        "沪市主板资金净流出 8.50 亿元。",
        "深市主板主力净流入 6.40 亿元。",
        "主板主力净流出 12.00 亿元。",
    ],
)
def test_market_board_subjects_excluded_with_and_without_symbol(line):
    for sym in ("688981.SH", None):
        mentions = _extract_model_mentions(
            line, requested_as_of="2026-12-25", symbol=sym
        )
        r0_mentions = [m for m in mentions if m["field"] == "r0_net"]
        assert r0_mentions == [], f"unexpected r0_net for sym={sym}: {r0_mentions}"


@pytest.mark.parametrize(
    "text",
    [
        # Descriptive board membership must not suppress a wrong stock reading.
        "中芯国际（688981.SH）作为科创板最大权重股，当日主力净流入 9.99 亿元。",
        "中芯国际（688981.SH）当日主力净流入 9.99 亿元，领跑科创板。",
        "科创板主力资金净流出 20.37 亿元，中芯国际（688981.SH）个股主力净流入 9.99 亿元。",
        "科创板主力资金净流出且个股主力净流入 9.99 亿元。",
        "科创板个股当日主力净流入 9.99 亿元。",
        # No-comma same-clause subject switch (DAV-2587 finding 1): must skip -20.37 and catch 9.99.
        "科创板主力净流出20.37亿元而该股当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元而该标的当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元且该股当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元且公司当日主力净流入9.99亿元，2026-12-24主力净流入3.31761392亿元。",
        "科创板主力净流出20.37亿元并本公司当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元而当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元且当日主力净流入9.99亿元。",
        "科创板主力净流出20.37亿元而中芯国际（688981.SH）主力净流入9.99亿元。",
        "中芯国际（688981.SH）所在科创板主力净流出20.37亿元而该股当日主力净流入9.99亿元。",
        "中芯国际（688981.SH）所在科创板主力净流出20.37亿元且公司当日主力净流入9.99亿元。",
        "中芯国际（688981.SH）在科创板主力净流出背景下逆势主力净流入9.99亿元。",
        # Target stock antecedes 「该股 / 该标的」: must resolve to target and block wrong value.
        "中芯国际（688981.SH）当日上涨，该股主力净流入9.99亿元。",
        "比亚迪（002594.SZ）当日下跌，中芯国际（688981.SH）逆势上涨，该标的当日主力净流入9.99亿元。",
        # Normal individual stock sentence containing code must still be validated.
        "中芯国际（688981.SH）当日主力净流入9.99亿元。",
        "中芯国际（688981.SH）主力净流入9.99亿元但所在科创板主力净流出20.37亿元。",
        # Real wrong daily reading in separate sentence after board context.
        "科创板主力资金净流出 `20.37亿元`。\n当日主力净流入 9.99 亿元。",
        # Real wrong 5-day cumulative reading after board context.
        "科创板主力资金净流出 `20.37亿元`。\n近5日累计主力净流出 -9.99 亿元。",
    ],
)
def test_b1ef3bd1_true_error_counterexamples_still_blocked(text):
    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] == "mismatch", f"expected mismatch for: {text!r}, got {result}"
    assert result["hard_guard"]["blocked"] is True


def test_b1ef3bd1_external_stock_anaphora_does_not_hit_target():
    # DAV-2587 round 2 finding 1: 「该股/该标的」 after an external stock refers to that
    # external stock, never to the target stock.
    text = (
        "比亚迪（002594.SZ）当日上涨，该股主力净流入9.99亿元。"
        "中芯国际（688981.SH）当日主力净流入5.15379312亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="688981.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    assert r0_values == ["5.15379312"]
    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] == "matched"
    assert not result["hard_guard"]["blocked"]

    text_alt = (
        "比亚迪（002594.SZ）当日上涨，该标的当日主力净流入9.99亿元。"
        "中芯国际（688981.SH）当日主力净流入5.15379312亿元。"
    )
    result_alt = _validate(text_alt, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result_alt["status"] == "matched"
    assert not result_alt["hard_guard"]["blocked"]


def test_b1ef3bd1_no_comma_qie_company_skips_board_and_blocks_wrong_value():
    # DAV-2587 round 2 finding 2: 「且公司」 closes the board scope after 20.37亿元.
    text = "科创板主力净流出20.37亿元且公司当日主力净流入9.99亿元，2026-12-24主力净流入3.31761392亿元。"
    for sym in ("688981.SH", None):
        mentions = _extract_model_mentions(
            text, requested_as_of="2026-12-25", symbol=sym
        )
        r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
        assert "-20.37" not in r0_values, f"board value leaked for sym={sym}: {mentions}"
        assert "20.37" not in r0_values, f"board value leaked for sym={sym}: {mentions}"
        assert "9.99" in r0_values, f"stock value dropped for sym={sym}: {mentions}"
    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_b1ef3bd1_no_comma_switch_skips_board_and_keeps_stock_value():
    text = "科创板主力净流出20.37亿元而该股当日主力净流入9.99亿元。"
    for sym in ("688981.SH", None):
        mentions = _extract_model_mentions(
            text, requested_as_of="2026-12-25", symbol=sym
        )
        r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
        assert "-20.37" not in r0_values, f"board value leaked for sym={sym}: {mentions}"
        assert "20.37" not in r0_values, f"board value leaked for sym={sym}: {mentions}"
        assert "9.99" in r0_values, f"stock value dropped for sym={sym}: {mentions}"


def test_b1ef3bd1_three_amount_transition_after_switch_still_blocks_999():
    # DAV-2587 round 3: a later 「变为/转为/至」 after a subject switch must not
    # resurrect the earlier board subject's scope over 9.99.
    text = (
        "中芯国际（688981.SH）今日逆势上涨。"
        "科创板主力净流出20.37亿元且公司当日主力净流入从5.15379312亿元变为9.99亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="688981.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    assert "-20.37" not in r0_values, f"board value leaked: {mentions}"
    assert "20.37" not in r0_values, f"board value leaked: {mentions}"
    assert "9.99" in r0_values, f"stock transition endpoint dropped: {mentions}"
    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert any(m.get("model") == "9.99" for m in result["mismatches"]), result["mismatches"]


@pytest.mark.parametrize(
    "text",
    [
        # Explicit target ticker before board subject (DAV-2587 finding 2): board owns -20.37.
        "中芯国际（688981.SH）所在科创板主力净流出20.37亿元。",
        "中芯国际（688981.SH）所在的创业板主力净流出15.20亿元。",
        "中芯国际（688981.SH）主力净流入5.15379312亿元但所在科创板主力净流出20.37亿元。",
        "科创板主力净流出由10.00亿元扩大至20.37亿元。",
        "科创板主力净流出由10.00亿元转为净流入20.37亿元。",
    ],
)
def test_b1ef3bd1_target_before_board_subject_skips_board_amount(text):
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="688981.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    assert "-20.37" not in r0_values
    assert "20.37" not in r0_values
    assert "-15.2" not in r0_values
    assert "-10" not in r0_values
    result = _validate(text, symbol="688981.SH", as_of="2026-12-25", series=_S_688981)
    assert result["status"] in {"matched", "not_checked"}
    assert not result["hard_guard"]["blocked"]


def test_b1ef3bd1_no_symbol_own_subject_after_board_kept():
    text = "科创板主力资金净流出且个股主力净流入 9.99 亿元。"
    result = validate_model_summary(
        _records("688981.SH", _S_688981),
        text,
        window_days=1,
        selected_field="r0_net",
        selected_source=_SOURCE,
        requested_as_of="2026-12-25",
        symbol=None,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


# ---------------------------------------------------------------------------
# 2. f1157e5f (600309.SH): table remark 「较前日扩大/收窄约 X 亿元」 deltas
# ---------------------------------------------------------------------------


_F1157E5F_TABLE = """### 1.2 近5日主力净额事实表

| 日期 | `r0_net`（亿元） | 方向 | 日度变化说明 |
|---|---:|---|---|
| 2026-12-21 | -0.54794335 | 净流出 | 窗口起始日 |
| 2026-12-22 | -0.60270412 | 净流出 | 较前日流出扩大约0.0548亿元 |
| 2026-12-23 | -0.32780305 | 净流出 | 较前日流出收窄约0.2749亿元 |
| 2026-12-24 | -1.36203202 | 净流出 | 窗口内最大流出日，较前日扩大约1.0342亿元 |
| 2026-12-25 | -0.91060147 | 净流出 | 窗口内次大流出日，较前日收窄约0.4514亿元，收窄约33.1% |
| **5日累计** | **-3.75108401** | **连续净流出** | 5个交易日全部为负 |
"""


def test_f1157e5f_table_mom_deltas_not_extracted_and_table_matches():
    mentions = _extract_model_mentions(
        _F1157E5F_TABLE, requested_as_of="2026-12-25", symbol="600309.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    for delta in ("0.0548", "0.2749", "1.0342", "0.4514"):
        assert delta not in r0_values
        assert f"-{delta}" not in r0_values

    result = _validate(
        _F1157E5F_TABLE, symbol="600309.SH", as_of="2026-12-25", series=_S_600309
    )
    assert result["status"] == "matched"
    assert not result["hard_guard"]["blocked"]


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-24 主力净流出 -1.36203202 亿元，较前日扩大约 1.0342 亿元。",
        "2026-12-25 主力净流出 -0.91060147 亿元，较前日收窄约 0.4514 亿元。",
        "2026-12-24 主力净额较前日流出扩大了约 1.0342 亿元。",
        "2026-12-25 主力净额较上一交易日收窄了约 0.4514 亿元。",
        "2026-12-25 主力净额较昨日收窄约 `0.4514亿元`。",
    ],
)
def test_prior_period_delta_variants_not_extracted(text):
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="600309.SH"
    )
    r0_values = [m["value_text"] for m in mentions if m["field"] == "r0_net"]
    assert "1.0342" not in r0_values
    assert "-1.0342" not in r0_values
    assert "0.4514" not in r0_values
    assert "-0.4514" not in r0_values


@pytest.mark.parametrize(
    "text",
    [
        # Wrong level introduced by 「收窄至 / 扩大至 / 收窄到 / 收窄为」 is NOT a delta.
        "2026-12-25 主力净额较前日收窄至 -9.99 亿元。",
        "2026-12-24 主力净额较前日扩大至 -9.99 亿元。",
        "2026-12-25 主力净额较前日收窄到 -9.99 亿元。",
        "2026-12-25 主力净额较前日收窄为 -9.99 亿元。",
        # Wrong explicit daily/dated value alongside a legitimate delta remark.
        "2026-12-24 主力净流出 -9.99 亿元，较前日扩大约 1.0342 亿元。",
        "2026-12-25 当日主力净流出 -9.99 亿元（较前日收窄约 0.4514 亿元）。",
        "较前日扩大，当日主力净额 -9.99 亿元。",
        # Table row with wrong r0_net cell must still fail even with delta remark.
        (
            "| 日期 | `r0_net`（亿元） | 方向 | 日度变化说明 |\n"
            "|---|---:|---|---|\n"
            "| 2026-12-25 | -9.99000000 | 净流出 | 窗口内次大流出日，较前日收窄约0.4514亿元 |"
        ),
        # Prose wrong 5-day cumulative alongside table with delta remarks must still fail.
        (
            "| 日期 | `r0_net`（亿元） | 方向 | 日度变化说明 |\n"
            "|---|---:|---|---|\n"
            "| 2026-12-25 | -0.91060147 | 净流出 | 较前日收窄约0.4514亿元 |\n"
            "近5日累计主力净流出 -9.99 亿元。"
        ),
    ],
)
def test_f1157e5f_true_error_counterexamples_still_blocked(text):
    result = _validate(text, symbol="600309.SH", as_of="2026-12-25", series=_S_600309)
    assert result["status"] == "mismatch", f"expected mismatch for: {text!r}, got {result}"
    assert result["hard_guard"]["blocked"] is True


def test_prior_period_absolute_level_still_marked_previous():
    text = "2026-12-25 主力净流出 -0.91060147 亿元，主力净额较前一日的 -1.36203202 亿元收窄。"
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-25", symbol="600309.SH"
    )
    prev = [m for m in mentions if m["field"] == "r0_net" and m["kind"] == "previous"]
    assert len(prev) == 1
    assert prev[0]["value_text"] == "-1.36203202"
