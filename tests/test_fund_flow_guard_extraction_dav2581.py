"""DAV-2581 attribution regressions for the 2026-12-24 mismatch samples."""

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


_S_601127 = [
    ("2026-12-22", "-0.5000"),
    ("2026-12-23", "-0.9820"),
    ("2026-12-24", "-0.32632744"),
]

_S_002371 = [
    ("2026-12-22", "-3.1589"),
    ("2026-12-23", "-1.5187"),
    ("2026-12-24", "-2.73556032"),
]

_S_600028 = [
    ("2026-12-23", "0.1000"),
    ("2026-12-24", "-0.19615187"),
]


# ---------------------------------------------------------------------------
# 1. 91d84cba (601127.SH): sentence-lead date + component amount + 但当日
# ---------------------------------------------------------------------------


def test_91d84cba_prior_day_anaphoric_dangri_binds_to_1223():
    text = (
        "12-23 小单 +1.0848亿元为5日最大承接，但当日主力净流出 -0.9820亿元、"
        "价格继续下行；12-24 小单承接骤降至 +2638万元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-24", symbol="601127.SH"
    )
    r0_mentions = [m for m in mentions if m["field"] == "r0_net"]
    assert len(r0_mentions) == 1
    assert r0_mentions[0]["kind"] == "dated"
    assert r0_mentions[0]["date"] == "2026-12-23"
    assert r0_mentions[0]["value_text"] == "-0.982"

    result = _validate(text, symbol="601127.SH", as_of="2026-12-24", series=_S_601127)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


def test_91d84cba_comparison_and_transition_lines_pass():
    text = (
        "12-24 净流出 -0.3263亿元，较12-23的 -0.9820亿元收窄66.8%。\n"
        "支持证据：主力净流出规模由 -0.9820亿收窄至 -0.3263亿（-66.8%）。"
    )
    result = _validate(text, symbol="601127.SH", as_of="2026-12-24", series=_S_601127)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


def test_91d84cba_multi_component_prefix_binds_to_1223():
    text = "12-23 超大单 -0.9414亿、大单 -0.5773亿，当日主力净流出 -1.5187亿。"
    result = _validate(text, symbol="002371.SZ", as_of="2026-12-24", series=_S_002371)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


# ---------------------------------------------------------------------------
# 2. 8501bedb (002371.SZ): sentence-lead date + 大单 paren + 主力净流出规模最小
# ---------------------------------------------------------------------------


def test_8501bedb_prior_day_with_large_order_prefix_binds_to_1223():
    text = (
        "12-23 是 5 日中唯一大单也呈净流出的交易日（-0.5773 亿），"
        "主力净流出规模最小（-1.5187 亿），且当日成交量 795.0 万股为三日最低（阶段一）。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-24", symbol="002371.SZ"
    )
    r0_mentions = [m for m in mentions if m["field"] == "r0_net"]
    assert len(r0_mentions) == 1
    assert r0_mentions[0]["kind"] == "dated"
    assert r0_mentions[0]["date"] == "2026-12-23"
    assert r0_mentions[0]["value_text"] == "-1.5187"

    result = _validate(text, symbol="002371.SZ", as_of="2026-12-24", series=_S_002371)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


def test_8501bedb_comparison_line_passes():
    text = (
        "12-24 单日流出规模在下跌日中居第二（-2.7356 亿），"
        "但显著大于 12-23 的 -1.5187 亿（扩大 80.1%）。"
    )
    result = _validate(text, symbol="002371.SZ", as_of="2026-12-24", series=_S_002371)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


# ---------------------------------------------------------------------------
# 3. f5555a0a (600028.SH): circulating market cap magnitude without 的
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "可确认的硬事实是：**-0.0036%的流通市值占比，意味着12-24的主力净额变动对5440亿量级流通盘而言属于统计噪声级别。**",
        "对 5440 亿元量级流通市值而言，当日波动属噪声级别。",
        "在5440亿量级的流通盘与日均8亿元成交额背景下，属统计噪声。",
        "隐含流通市值约5440亿元量级，12-24 主力净流出 0.1962 亿元。",
    ],
)
def test_f5555a0a_circ_mcap_magnitude_is_ignored(text):
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-24", symbol="600028.SH"
    )
    assert not any(
        m["field"] == "r0_net" and m["value_text"] == "5440" for m in mentions
    )
    result = _validate(text, symbol="600028.SH", as_of="2026-12-24", series=_S_600028)
    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


# ---------------------------------------------------------------------------
# 4. Adversarial / true-error counterexamples (must STILL block)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_id", "text", "symbol", "series"),
    [
        (
            "shift_jinri",
            "12-23 小单 +1.0848亿元，但今日主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "shift_dangqian",
            "12-23 小单 +1.0848亿元，但当前单日主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "shift_jiezhi",
            "12-23 小单 +1.0848亿元，但截至分析日主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "shift_suihou",
            "12-23 小单 +1.0848亿元，随后主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "shift_ciri",
            "12-23 小单 +1.0848亿元，次日主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "wrong_value_on_1223_dangri",
            "12-23 小单 +1.0848亿元，但当日主力净流出 -9.99亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "wrong_value_on_1223_large_order",
            "12-23 是 5 日中唯一大单也呈净流出的交易日（-0.5773 亿），主力净流出规模最小（-9.99 亿）。",
            "002371.SZ",
            _S_002371,
        ),
        (
            "swapped_today_value_into_1223",
            "12-23 小单 +1.0848亿元，但当日主力净流出 -0.3263亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "prefix_has_main_force_stays_daily",
            "12-23 主力净流出 -0.9820亿元，但当日主力净流出 -9.99亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "comparison_ref_date_not_inherited",
            "较 12-23 小单 +1.0848亿元，主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "date_range_prefix_not_inherited",
            "12-23 至 12-24 小单 +1.0848亿元，当日主力净流出 -0.9820亿元。",
            "601127.SH",
            _S_601127,
        ),
        (
            "explicit_clause_date_wins",
            "12-23 大单 -0.5773亿，12-24 主力净流出 -9.99亿。",
            "002371.SZ",
            _S_002371,
        ),
        (
            "magnitude_main_force_still_blocked",
            "12-24 主力净额变动为 5440 亿量级主力净流出。",
            "600028.SH",
            _S_600028,
        ),
        (
            "circ_cap_ignored_but_real_daily_error_blocked",
            "对5440亿量级流通盘而言，12-24主力净流出 -9.99 亿元。",
            "600028.SH",
            _S_600028,
        ),
        (
            "wrong_transition_endpoint_blocked",
            "主力净流出规模由 -0.9820亿收窄至 -9.99亿。",
            "601127.SH",
            _S_601127,
        ),
        (
            "wrong_cumulative_interval_blocked",
            "近3日累计主力净额 -99.99 亿元。",
            "601127.SH",
            _S_601127,
        ),
    ],
)
def test_true_errors_still_blocked(case_id, text, symbol, series):
    result = _validate(text, symbol=symbol, as_of="2026-12-24", series=series)
    assert result["hard_guard"]["blocked"] is True, case_id
    assert result["status"] == "mismatch", case_id
    assert result["mismatches"], case_id


# ---------------------------------------------------------------------------
# 5. DAV-2583 review regressions: A1-A9, B1-B18, C1-C4, D1-D5b, E1/E2/E4
# ---------------------------------------------------------------------------

_S_601127_5D = [
    ("2026-12-18", "0.2"),
    ("2026-12-19", "-0.4"),
    ("2026-12-22", "-0.5"),
    ("2026-12-23", "-0.9820"),
    ("2026-12-24", "-0.32632744"),
]

_S_601127_6D = [("2026-12-17", "1.0"), *_S_601127_5D]


@pytest.mark.parametrize(
    ("case_id", "text", "series", "expected_status", "expected_blocked"),
    [
        ("A1", "12-23 小单 +1.0848亿元，近5日累计主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A2", "12-23 小单 +1.0848亿元，5日累计主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A8", "12-23 小单 +1.0848亿元，近5日主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A9", "12-23 小单 +1.0848亿元，过去5个交易日主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A5", "12-23 小单 +1.0848亿元，近3日累计主力净流出 -1.8820亿元。", _S_601127_5D, "mismatch", True),
        ("C3", "12-10 小单 +1.0848亿元，近5日累计主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A3", "12-23 小单 +1.0848亿元，近3日累计主力净流出 -1.8083亿元。", _S_601127_5D, "matched", False),
        ("A4", "12-23 大单 -0.5773亿元，3日累计主力净流出 -1.8083亿元。", _S_601127_5D, "matched", False),
        ("A6", "12-23 小单 +1.0848亿元，近5日累计主力净流出 -2.0083亿元。", _S_601127_6D, "matched", False),
        ("A7_symbol_window", "12-23 小单 +1.0848亿元，近五日累计主力净流出 -99.99亿元。", _S_601127_5D, "mismatch", True),
        ("A_trailing_cum_paren", "12-23 小单 +1.0848亿元，主力净流出 -99.99亿元（近5日累计）。", _S_601127_5D, "mismatch", True),
    ],
)
def test_dav2583_rolling_window_not_hijacked_by_lead_date(
    case_id, text, series, expected_status, expected_blocked
):
    result = _validate(text, symbol="601127.SH", as_of="2026-12-24", series=series)
    assert result["status"] == expected_status, (case_id, result)
    assert result["hard_guard"]["blocked"] is expected_blocked, (case_id, result)


@pytest.mark.parametrize(
    ("case_id", "text"),
    [
        ("B1", "12-23 小单 +1.0848亿元，隔日主力净流出 -0.9820亿元。"),
        ("B2", "12-23 小单 +1.0848亿元，第二天主力净流出 -0.9820亿元。"),
        ("B3", "12-23 小单 +1.0848亿元，下个交易日主力净流出 -0.9820亿元。"),
        ("B4", "12-23 小单 +1.0848亿元，后一交易日主力净流出 -0.9820亿元。"),
        ("B5", "12-23 小单 +1.0848亿元，后一日主力净流出 -0.9820亿元。"),
        ("B6", "12-23 小单 +1.0848亿元，而后主力净流出 -0.9820亿元。"),
        ("B7", "12-23 小单 +1.0848亿元，后续主力净流出 -0.9820亿元。"),
        ("B8", "12-22 小单 +1.0848亿元，昨日主力净流出 -0.5000亿元。"),
        ("B9", "12-23 小单 +1.0848亿元，当下主力净流出 -0.9820亿元。"),
        ("B10", "12-23 小单 +1.0848亿元，如今主力净流出 -0.9820亿元。"),
        ("B11", "12-23 小单 +1.0848亿元，现在主力净流出 -0.9820亿元。"),
        ("B12", "12-23 小单 +1.0848亿元，本交易日主力净流出 -0.9820亿元。"),
        ("B13", "12-23 小单 +1.0848亿元，分析日主力净流出 -0.9820亿元。"),
        ("B14", "12-23 小单 +1.0848亿元，其后主力净流出 -0.9820亿元。"),
        ("B15", "12-23 小单 +1.0848亿元，紧接着主力净流出 -0.9820亿元。"),
        ("B16", "12-23 小单 +1.0848亿元，T+1日主力净流出 -0.9820亿元。"),
        ("B17", "12-23 小单 +1.0848亿元隔日走弱，主力净流出 -0.9820亿元。"),
        ("B18", "12-23 小单 +1.0848亿元，而本交易日主力净流出 -0.9820亿元。"),
        ("B_getian", "12-23 小单 +1.0848亿元，隔天主力净流出 -0.9820亿元。"),
        ("B_xiayi", "12-23 小单 +1.0848亿元，下一交易日主力净流出 -0.9820亿元。"),
        ("B_xiayi_ge", "12-23 小单 +1.0848亿元，下一个交易日主力净流出 -0.9820亿元。"),
        ("B_xiayi_ri", "12-23 小单 +1.0848亿元，下一日主力净流出 -0.9820亿元。"),
        ("B_houyitian", "12-23 小单 +1.0848亿元，后一天主力净流出 -0.9820亿元。"),
        ("B_xianjieduan", "12-23 小单 +1.0848亿元，现阶段主力净流出 -0.9820亿元。"),
        ("B_yanxia", "12-23 小单 +1.0848亿元，眼下主力净流出 -0.9820亿元。"),
        ("B_zuotian", "12-22 小单 +1.0848亿元，昨天主力净流出 -0.5000亿元。"),
        ("B_qianyiri", "12-22 小单 +1.0848亿元，前一日主力净流出 -0.5000亿元。"),
        ("B_shangyiri", "12-22 小单 +1.0848亿元，上一交易日主力净流出 -0.5000亿元。"),
        ("C1", "12-10 小单 +1.0848亿元，隔日主力净流出 -99.99亿元。"),
        ("C2", "12-10 小单 +1.0848亿元，当下主力净流出 -99.99亿元。"),
        ("C4", "12-10 小单 +1.0848亿元，本交易日主力净流出 -99.99亿元。"),
    ],
)
def test_dav2583_temporal_shift_expressions_still_blocked(case_id, text):
    result = _validate(text, symbol="601127.SH", as_of="2026-12-24", series=_S_601127_5D)
    assert result["hard_guard"]["blocked"] is True, (case_id, result)
    assert result["status"] == "mismatch", (case_id, result)


@pytest.mark.parametrize(
    ("case_id", "text"),
    [
        ("D1", "12-23 小单承接走弱，主力资金大幅净流出 -0.9820亿元，主力净流出 -0.9820亿元。"),
        ("D1b", "12-23 小单承接走弱，主力资金大幅净流出 -0.9820亿元，但当日主力净流出 -0.9820亿元。"),
        ("D2", "12-23 小单承接走弱，主力连续净流出 -0.9820亿元，主力净流出 -0.9820亿元。"),
        ("D3", "12-23 小单承接走弱，主力流出 0.9820亿元，主力净流出 -0.9820亿元。"),
        ("D4", "12-23 小单承接走弱且成交额 41亿元，主力净流出 -0.9820亿元。"),
        ("D5", "12-23 小单 +1.0848亿元，主力净流出 -3263万元，主力净流出 -0.9820亿元。"),
        ("D5b", "12-23 小单 +1.0848亿元，主力净流出 -9820万元，但当日主力净流出 -0.9820亿元。"),
    ],
)
def test_dav2583_prefix_main_force_and_clause_boundary_blocked(case_id, text):
    result = _validate(text, symbol="601127.SH", as_of="2026-12-24", series=_S_601127_5D)
    assert result["hard_guard"]["blocked"] is True, (case_id, result)
    assert result["status"] == "mismatch", (case_id, result)


@pytest.mark.parametrize(
    ("case_id", "text"),
    [
        ("E1", "对5440亿量级市值而言，主力净流出 -9.99亿元。"),
        ("E2", "对50亿量级成交额而言，主力净流出 -9.99亿元。"),
        ("E4", "12-24 主力净流出 5440亿量级主力净流出。"),
    ],
)
def test_dav2583_auxiliary_suffix_counterexamples_blocked(case_id, text):
    result = _validate(text, symbol="600028.SH", as_of="2026-12-24", series=_S_600028)
    assert result["hard_guard"]["blocked"] is True, (case_id, result)
    assert result["status"] == "mismatch", (case_id, result)
