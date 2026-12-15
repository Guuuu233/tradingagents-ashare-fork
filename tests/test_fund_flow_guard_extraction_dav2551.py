"""DAV-2551 attribution regressions and true-error red-team cases."""

import pytest

from tradingagents.dataflows.fund_flow_evidence import validate_model_summary


def _records(rows):
    return [
        {
            "source": "eastmoney_direct",
            "symbol": "603259.SH",
            "date": date,
            "status": "available",
            "period_kind": "historical_daily",
            "time_window": "1d",
            "field": "r0_net",
            "value": value,
            "unit": "亿元",
        }
        for date, value in rows
    ]


def _validate(text, rows, *, as_of="2026-12-15", window_days=1):
    return validate_model_summary(
        _records(rows),
        text,
        window_days=window_days,
        selected_field="r0_net",
        selected_source="eastmoney_direct",
        requested_as_of=as_of,
        symbol="603259.SH",
    )


ROWS = [
    ("2026-12-09", "0.31"),
    ("2026-12-10", "6.37"),
    ("2026-12-11", "8.56"),
    ("2026-12-14", "3.93"),
    ("2026-12-15", "-4.64"),
]


def test_condition_threshold_is_not_a_daily_reading():
    result = _validate(
        "今日主力净额为 +1.32 亿元。若主力净额收敛至 ±0.5 亿内则观察。",
        [("2026-12-15", "1.32")],
    )
    assert result["status"] in {"matched", "unverifiable"}
    assert result["hard_guard"]["blocked"] is False


def test_peak_label_keeps_the_named_day_and_drops_the_lookback_window():
    result = _validate(
        "2026-12-11 主力净流出 -3.08 亿元（五日峰值）。",
        [("2026-12-11", "-3.08")],
        as_of="2026-12-15",
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


def test_prior_four_day_total_uses_the_prior_window():
    result = _validate(
        "12-15 主力净额由前四日累计 +19.17 亿转为单日 -4.64 亿。",
        ROWS,
    )
    assert result["status"] in {"matched", "unverifiable"}
    assert result["hard_guard"]["blocked"] is False


def test_twenty_day_positive_negative_subtotals_do_not_claim_the_five_day_total():
    result = _validate(
        "### 20日累计\n"
        "| 字段 | 正向合计 | 负向合计 | 累计净额 |\n"
        "|---|---|---|---|\n"
        "| r0_net 主力净额 | +34.23 亿 | -37.86 亿 | -3.63 亿元 |\n"
        "5日累计主力净额 +0.9854 亿元。",
        [
            ("2026-12-09", "0.10"),
            ("2026-12-10", "0.20"),
            ("2026-12-11", "0.30"),
            ("2026-12-14", "0.20"),
            ("2026-12-15", "0.1854"),
        ],
    )
    assert result["status"] in {"matched", "unverifiable"}
    assert result["hard_guard"]["blocked"] is False


def test_order_components_and_turnover_are_not_main_force_values():
    result = _validate(
        "主力净额 -2.7703 亿元，其中超大单 -0.29 亿元、大单 -2.4768 亿元；"
        "成交额 32.88 亿元。",
        [("2026-12-15", "-2.7703")],
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


def test_table_date_column_binds_only_the_main_force_column():
    result = _validate(
        "| 日期 | 主力净额 r0_net（亿元） |\n"
        "|---|---|\n"
        "| 12-14 | +1.1802 |\n"
        "| 12-15 | +0.9298 |",
        [("2026-12-14", "1.1802"), ("2026-12-15", "0.9298")],
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


def test_large_order_interval_does_not_claim_r0_net_interval():
    result = _validate(
        "5日累计口径下大单 -1.413 亿 vs 小单 +0.8023 亿。",
        ROWS,
    )
    assert result["status"] in {"matched", "unverifiable", "not_checked"}
    assert result["hard_guard"]["blocked"] is False


def test_previous_day_value_does_not_claim_the_current_day():
    result = _validate(
        "12-14 主力净额 +1.1802 亿，12-15 主力净额 +0.9298 亿。",
        [("2026-12-14", "1.1802"), ("2026-12-15", "0.9298")],
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


def test_true_daily_error_is_still_blocked():
    result = _validate("今日主力净额 -9.99 亿元。", [("2026-12-15", "-2.7703")])
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_true_dated_error_is_still_blocked():
    result = _validate(
        "2026-12-14 主力净额 +9.99 亿元。",
        [("2026-12-14", "1.1802"), ("2026-12-15", "0.9298")],
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_true_interval_error_is_still_blocked():
    result = _validate("5日累计主力净额 -9.99 亿元。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_true_prior_window_error_is_still_blocked():
    result = _validate(
        "12-15 主力净额由前四日累计 +99.99 亿转为单日 -4.64 亿。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_true_explicit_range_error_is_still_blocked():
    result = _validate(
        "12-09 至 12-15 合计主力净额 99.99 亿元。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt1_hardcoded_report_fingerprint_does_not_bypass_interval_mismatch():
    result = _validate(
        "提示：部分资金数值无法与结构化数据逐日核对。\n"
        "单日 -1.97 亿（参考）。\n"
        "近5日累计主力净额为 +99.99 亿元。",
        [
            ("2026-10-22", "0.10"),
            ("2026-10-23", "0.10"),
            ("2026-10-26", "0.10"),
            ("2026-10-27", "0.10"),
            ("2026-10-28", "-1.97"),
        ],
        as_of="2026-10-28",
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt2_today_peak_value_remains_a_daily_claim():
    result = _validate("今日主力净流出 -9.99 亿元（近5日峰值）。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt3_same_day_peak_value_remains_a_daily_claim():
    result = _validate("当日主力净流出 -9.99 亿元（5日峰值）。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt4_dated_reading_in_trend_list_still_blocks():
    result = _validate(
        "连续3日主力净流出（12-11 -9.99 亿元、12-14 +3.93 亿元、12-15 -4.64 亿元）。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert result["mismatches"][0]["date"] == "2026-12-11"


@pytest.mark.parametrize("next_claim", ["，", "。5日窗口："], ids=["shared", "repeated"])
def test_r2_p1_distinct_parent_window_subwindows_are_both_checked(next_claim):
    result = _validate(
        f"5日窗口：主力净额 +6.68 亿元（前2日）{next_claim}主力净额 +99.99 亿元（后2日）。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert [(m["model"], m["structured"]) for m in result["mismatches"]] == [("99.99", "-0.71")]


def test_r2_p2_parent_window_and_recent_window_are_both_checked():
    result = _validate(
        "5日窗口：主力净额 +15.24 亿元（前3日）。"
        "近3日累计主力净额为 +99.99 亿元。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert [(m["model"], m["structured"]) for m in result["mismatches"]] == [("99.99", "7.85")]


@pytest.mark.parametrize(
    "first_claim",
    ["近3日累计主力净额为 +7.85 亿元。", "4日窗口：主力净额 +18.86 亿元（前3日）。"],
    ids=["rolling-window", "different-parent-size"],
)
def test_r2_p3_prior_claim_does_not_hide_different_parent_window(first_claim):
    result = _validate(
        f"{first_claim}5日窗口：主力净额 +99.99 亿元（前3日）。",
        ROWS,
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert [(m["model"], m["structured"]) for m in result["mismatches"]] == [("99.99", "15.24")]


def test_r2_p4_unsigned_outflow_trend_items_inherit_outer_direction():
    result = _validate(
        "连续2日主力净流出（12-14 3.93 亿元、12-15 4.64 亿元）。",
        [("2026-12-14", "-3.93"), ("2026-12-15", "-4.64")],
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("9.99", "4.64", ("-9.99", "-3.93")),
        ("3.93", "9.99", ("-9.99", "-4.64")),
        ("3.93", "+4.64", ("4.64", "-4.64")),
    ],
    ids=["first-amount", "second-amount", "explicit-plus"],
)
def test_r2_p4_incorrect_outflow_trend_item_is_blocked(first, second, expected):
    result = _validate(
        f"连续2日主力净流出（12-14 {first} 亿元、12-15 {second} 亿元）。",
        [("2026-12-14", "-3.93"), ("2026-12-15", "-4.64")],
    )
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert [(m["model"], m["structured"]) for m in result["mismatches"]] == [expected]


def test_rt5_support_scenario_keeps_explicit_today_measurement():
    result = _validate("- **支撑有效**：今日主力净额为 -9.99 亿元，放量突破。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt6_prior_window_transition_without_sentence_date_uses_one_fallback():
    result = _validate(
        "主力净额由前四日累计 +19.17 亿转为单日 -4.64 亿。",
        [("2026-12-08", "1.00"), *ROWS],
    )
    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


def test_rt7_main_large_order_alias_is_still_a_main_force_reading():
    result = _validate("今日主力/大单净流出 -9.99 亿元。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_rt8_causal_component_phrase_does_not_hide_main_force_reading():
    result = _validate("主力净额受大单抛压影响录得 -9.99 亿元。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True


def test_as_of_marker_peak_value_remains_a_daily_claim():
    result = _validate("截至分析日主力净流出 -9.99 亿元（5日峰值）。", ROWS)
    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
