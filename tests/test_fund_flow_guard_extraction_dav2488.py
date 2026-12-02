"""DAV-2488: compare only an amount asserted for its own subject and period."""

import pytest

from tradingagents.dataflows.fund_flow_evidence import (
    _extract_model_mentions,
    validate_model_summary,
)


DAYS = ("17", "18", "19", "20", "23")
VALUES = ("-0.44435202", "-1.97169424", "-2.05396976", "-2.87251792", "1.31667424")


def _validate(text, field="r0_net"):
    records = [
        {
            "source": "eastmoney_direct",
            "symbol": "600887.SH",
            "date": f"2026-11-{day}",
            "status": "available",
            "period_kind": "historical_daily",
            "window": "1d",
            "field": field,
            "value": value,
            "unit": "亿元",
        }
        for day, value in zip(DAYS, VALUES)
    ]
    return validate_model_summary(
        records,
        text,
        window_days=1,
        selected_field=field,
        selected_source="eastmoney_direct",
        requested_as_of="2026-11-23",
        symbol="600887.SH",
    )


@pytest.mark.parametrize("text", [
    "阶段一报告引用 11-20 主力净流出 99 亿元，与本序列口径不同。",
    "| 情景 | 触发条件 | 备注 |\n|---|---|---|\n| 承接 | 次日主力净额 ≥99 亿元 | 当日复盘 |",
    "| 日期 | r0_net（亿元） | 前四日均值（99亿元） |\n|---|---|---|\n| 11-23 | +1.32 | — |",
    "今日 r0_net 为 1.32 亿元，对应缩量阴线，量能比 11-20 多约 23%。",
    "主力净额为 1.32 亿元，对应约 99 亿元流通市值。",
    "主力净额约 99 亿元成交额的 1.3%。",
    "去掉这一天，其余 4 天合计主力净额 99 亿元。",
    "| 日期 | 指数主力净流入 | 个股主力净额 |\n|---|---|---|\n| 11-23 | 99 亿元 | +1.32 亿元 |",
])
def test_non_assertions_and_correct_asof_are_released(text):
    result = _validate(text)
    assert not result["hard_guard"]["blocked"], result["mismatches"]


@pytest.mark.parametrize("text, wrong", [
    ("阶段一报告引用 11-20 主力净流出 99 亿元，与本序列 11-20 主力净流出 5 亿元口径不同。", "-5"),
    ("今日 r0_net 为 9.99 亿元，对应缩量阴线，量能比 11-20 多约 23%。", "9.99"),
    ("| 日期 | 主力净额（亿元） |\n|---|---|\n| 11-23 | 9.99 |", "9.99"),
    ("终结了此前连续 4 个交易日主力净流出（累计流出 8 亿元）。", "-8"),
    ("近 4 个交易日主力净流出（累计流出 7.34 亿元）。", "-7.34"),
    ("今日主力净额 +9.99 亿元，总流入 99 亿元。", "9.99"),
])
def test_wrong_own_value_blocks_at_its_date_or_window(text, wrong):
    result = _validate(text)
    assert result["hard_guard"]["blocked"]
    assert {mismatch["model"] for mismatch in result["mismatches"]} == {wrong}


def test_preceding_four_days_exclude_asof():
    result = _validate("终结了此前连续 4 个交易日主力净流出（累计流出 7.34 亿元）。")
    assert result["status"] == "matched", result


def test_correct_daily_reading_cannot_hide_a_later_explicit_wrong_reading():
    result = _validate("今日主力净额为 +1.32 亿元。今日主力净额为 +9.99 亿元。")
    assert result["model_daily"] == {"r0_net": "1.32"}
    assert [m["model"] for m in result["mismatches"]] == ["9.99"]
    assert result["hard_guard"]["blocked"] is True


def test_wrong_four_day_window_cannot_be_hidden_by_the_prior_four_day_window():
    result = _validate(
        "此前连续 4 个交易日主力净流出（累计流出 7.34 亿元）。"
        "近 4 个交易日主力净流出（累计流出 7.34 亿元）。"
    )
    assert result["hard_guard"]["blocked"] is True
    assert [(m["window_start"], m["window_end"]) for m in result["mismatches"]] == [
        ("2026-11-18", "2026-11-23"),
    ]


def test_derived_amount_does_not_shadow_reading():
    result = _validate("由流通市值和净额占比倒推主力净额 99 亿元。今日主力净额 +9.99 亿元。")
    assert [m["model"] for m in result["mismatches"]] == ["9.99"]


@pytest.mark.parametrize("field, label", [("r0_net", "主力净额"), ("netamount", "总资金净额")])
def test_following_gross_flow_with_its_own_amount_keeps_the_net_label(field, label):
    result = _validate(f"当日{label} +9.99 亿元 总流出 99 亿元。", field)
    assert [m["model"] for m in result["mismatches"]] == ["9.99"]


def _table(header, date, amount):
    return f"| 日期 | {header} |\n|---|---|\n| {date} | {amount} |"


@pytest.mark.parametrize(("header", "date", "amount", "status"), [
    pytest.param("5日累计主力净额（亿元）", "11-23", "-6.03", "matched", id="T1"),
    pytest.param("5日累计主力净额（亿元）", "11-23", "-9.99", "mismatch", id="T2"),
    pytest.param("主力净流出（亿元）", "11-20", "2.87", "matched", id="T3"),
    pytest.param("主力净流出（亿元）", "11-20", "9.99", "mismatch", id="T4"),
    pytest.param("阶段一主力净额（亿元）", "11-23", "99", "not_checked", id="T5"),
    pytest.param("主力净额（亿元）", "11-23", "9.99", "mismatch", id="T6"),
    pytest.param("近5日主力净额（亿元）", "11-23", "-6.03", "matched", id="T7"),
    pytest.param("近5日主力净额（亿元）", "11-23", "-9.99", "mismatch", id="T8"),
])
def test_review_table_header_scope(header, date, amount, status):
    assert _validate(_table(header, date, amount))["status"] == status


@pytest.mark.parametrize(("suffix", "expected"), [
    pytest.param("与东方财富 r0_net 的 -5.00 亿元不同，本报告以 r0_net 为准。", "-5", id="A1"),
    pytest.param("东方财富 r0_net 为 -5.00 亿元。", "-5", id="A2"),
    pytest.param("而 11-20 主力净流出为 5.00 亿元。", "-5", id="A3"),
    pytest.param("本股 11-20 主力净流出 5.00 亿元。", "-5", id="A4"),
    pytest.param("与其他来源报告引用的 11-20 主力净流出 88 亿元不同。", "not_checked", id="A5"),
    pytest.param("近 5 日累计主力净额为 -99.99 亿元。", "-99.99", id="A6"),
    pytest.param("与东方财富 r0_net 的 -2.87 亿元不同。", "matched", id="A7"),
])
def test_review_only_foreign_amount_is_excluded(suffix, expected):
    result = _validate(f"阶段一报告引用 11-20 主力净流出 99 亿元，{suffix}")
    if expected.startswith("-"):
        assert result["hard_guard"]["blocked"] is True
        assert [m["model"] for m in result["mismatches"]] == [expected]
    else:
        assert result["status"] == expected


@pytest.mark.parametrize("text", [
    pytest.param("上证指数主力净流出 99 亿元，今日 r0_net 为 +9.99 亿元。", id="B3"),
    pytest.param("今日主力净额较前4日均值放大至 +9.99 亿元。", id="C2"),
    pytest.param("今日主力净额较前4日均值（-1.84 亿元）回升至 +9.99 亿元。", id="C3"),
    pytest.param("主力净额在成交额放大下达 +9.99 亿元。", id="F3"),
    pytest.param("主力净额占流通市值 0.5% 达 +9.99 亿元。", id="F4"),
])
def test_review_background_cannot_hide_own_error(text):
    result = _validate(text)
    assert result["hard_guard"]["blocked"] is True
    assert [m["model"] for m in result["mismatches"]] == ["9.99"]


@pytest.mark.parametrize(("first", "last", "wrong", "date"), [
    pytest.param("-9.99", "-2.87", "-9.99", "2026-11-17", id="D1"),
    pytest.param("-0.44", "-9.99", "-9.99", "2026-11-20", id="D2"),
    pytest.param("-0.44", "-2.87", None, None, id="matched"),
])
def test_review_dated_transition_checks_both_endpoints(first, last, wrong, date):
    result = _validate(f"11-17 到 11-20 主力净额从 {first} 亿元降到 {last} 亿元。")
    if wrong is None:
        assert result["status"] == "matched", result
        assert result["model_dated"] == {"r0_net": "-0.44"}
    else:
        assert result["hard_guard"]["blocked"] is True
        assert [(m["model"], m.get("date")) for m in result["mismatches"]] == [(wrong, date)]


def test_review_d4_full_prior_window_is_still_checked():
    result = _validate("前 5 日累计主力净流出 99 亿元。")
    assert result["hard_guard"]["blocked"] is True
    assert [(m["model"], m["structured"]) for m in result["mismatches"]] == [("-99", "-6.0258597")]


@pytest.mark.parametrize(("amount", "status"), [
    ("-6.03", "matched"),
    ("-9.99", "mismatch"),
])
def test_explicit_postfixed_window_uses_right_endpoint(amount, status):
    result = _validate(f"5 日聚合主力资金净额录得 {amount} 亿元（11-17 至 11-23）。")
    assert result["status"] == status
    if status == "mismatch":
        assert result["mismatches"][0]["window_end"] == "2026-11-23"



@pytest.mark.parametrize("prefix", [
    "阶段一报告引用“东方财富 r0_net 为 99 亿元”。",
    '阶段一报告引用"东方财富 r0_net 为 99 亿元"。',
])
def test_vendor_inside_foreign_quote_does_not_make_it_an_own_reading(prefix):
    text = prefix + "今日主力净额为 +1.32 亿元。"
    result = _validate(text)
    assert result["status"] == "matched", result
    assert {m["value_text"] for m in _extract_model_mentions(text)} == {"1.32"}


def test_that_day_refers_to_earlier_date_in_the_same_sentence():
    result = _validate(
        "今日主力净额为 +1.32 亿元。伊利股份于 11 月 20 日放量，"
        "主力净额当日录得近 5 日最大单日净流出（-2.87 亿元）。"
    )
    assert result["status"] == "matched", result
    assert result["model_dated"] == {"r0_net": "-2.87"}


@pytest.mark.parametrize("amount,status", [("1.316674", "matched"), ("9.99", "mismatch")])
def test_selected_r0_net_equals_is_checked_even_in_a_bullet_that_mentions_thresholds(amount, status):
    text = (
        "2. 共识离散度高于阈值 0.2；来源选择层按固定优先级"
        f"采信东财 `r0_net={amount} 亿元` 作为方向依据。"
    )
    assert _validate(text)["status"] == status



@pytest.mark.parametrize(("text", "status"), [
    pytest.param("银行板块今日主力净流出 99 亿元。今日主力净额 +1.32 亿元。", "matched", id="B1"),
    pytest.param("上证指数主力净流出 99 亿元。", "not_checked", id="B2"),
    pytest.param("当日主力净额较前4日均值（-1.84 亿元）回升至 +1.32 亿元。", "matched", id="C1"),
    pytest.param("做多触发：股价放量站上 72.80 元，且当日主力净额超过 1.0 亿元。", "not_checked", id="C4"),
    pytest.param("主力净额从 -0.44 亿元降到 -1.97 亿元，再到 -2.05 亿元。", "not_checked", id="D3"),
    pytest.param("此前连续 4 个交易日主力净流出（累计流出 7.34 亿元）。", "matched", id="D5"),
    pytest.param("此前连续 4 个交易日主力净流出（累计流出 9.99 亿元）。", "mismatch", id="D6"),
    pytest.param("近 4 个交易日主力净流出（累计流出 5.58 亿元）。", "matched", id="D7"),
    pytest.param("近 4 个交易日主力净流出（累计流出 7.34 亿元）。", "mismatch", id="D8"),
    pytest.param("主力净额绝对规模相对于 4000 亿级流通盘极小。", "not_checked", id="F1"),
    pytest.param("主力净额对应约 2067 亿元流通市值。", "not_checked", id="F2"),
    pytest.param("11-20 主力净流出 2.87 亿元。11-20 主力净流出 9.99 亿元。", "matched", id="M1"),
    pytest.param("今日主力净额 +1.32 亿元。今日主力净额 +9.99 亿元。", "mismatch", id="M2"),
])
def test_review_guard_controls(text, status):
    assert _validate(text)["status"] == status


@pytest.mark.parametrize(("text", "status"), [
    pytest.param("总流入 99 亿元，总资金净额 +1.32 亿元。", "matched", id="E1"),
    pytest.param("总资金净额 +9.99 亿元 总流出 99 亿元。", "mismatch", id="E2"),
])
def test_review_gross_flow_controls(text, status):
    assert _validate(text, "netamount")["status"] == status
