"""DAV-2563 attribution regressions from four frozen report samples."""

import pytest

from tradingagents.dataflows.fund_flow_evidence import (
    _extract_model_mentions,
    validate_model_summary,
)


def _record(symbol, date, field, value, source):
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


def _validate(text, *, symbol, as_of, field, value, source, records=None):
    return validate_model_summary(
        records or [_record(symbol, as_of, field, value, source)],
        text,
        window_days=1,
        selected_field=field,
        selected_source=source,
        requested_as_of=as_of,
        symbol=symbol,
    )


def test_c833e27d_board_amount_does_not_claim_stock_netamount():
    result = _validate(
        "阶段一板块数据显示通信设备净流入 7.93亿元；"
        "本标的同花顺总净额为净流出 0.82亿元。",
        symbol="600941.SH",
        as_of="2026-12-17",
        field="netamount",
        value="-0.817463",
        source="ths_instant_snapshot",
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["status"] == "matched"
    assert result["model_daily"] == {"netamount": "-0.82"}


def test_c833e27d_right_side_comment_does_not_override_board_cell():
    result = _validate(
        "| 资金维度 | 数据表现 | 可观察信号定性（candidate） | 置信度 | 交易启示 |\n"
        "|---|---|---|---|---|\n"
        "| 板块协同 | 通信设备净流入7.93亿（第4）；通信行业36.40亿；本标的净流出 | "
        "板块—个股背离候选（口径不可比） | 低 | 个股非资金主线 |",
        symbol="600030.SH",
        as_of="2026-12-17",
        field="netamount",
        value="0.417103",
        source="ths_instant_snapshot",
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["status"] == "not_checked"
    assert result["model_daily"] == {}


def test_ee76e6c0_board_table_amount_does_not_claim_stock_netamount():
    result = _validate(
        "| 层级 | 口径 | 方向 | 数值 |\n"
        "|---|---|---|---|\n"
        "| 个股 | 总净额 | 流入 | +4171.03 万元 |\n"
        "| 非银金融板块（阶段一） | 板块主力/大单口径 | 净流出 | -9.18 亿元 |",
        symbol="600030.SH",
        as_of="2026-12-17",
        field="netamount",
        value="0.417103",
        source="ths_instant_snapshot",
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["mismatches"] == []


@pytest.mark.parametrize(
    "text",
    [
        "个股总净额 +4171 万与板块净流出 9.18 亿的方向分歧",
        "本标的净流出 0.82 亿而行业净流入 7.93 亿。",
        "个股当日主力净流入 0.2051 亿而板块主力净流出 9.18 亿。",
        "本股呈现资金承压与非银金融板块净流出 9.18 亿形成共振。",
    ],
    ids=["C1", "C2", "C3", "C4"],
)
def test_ee76e6c0_other_subject_amount_is_not_extracted(text):
    mentions = _extract_model_mentions(
        text,
        requested_as_of="2026-12-17",
        symbol="600030.SH",
    )

    assert not any(
        mention["field"] == "netamount" and mention["value_text"] == "-9.18"
        for mention in mentions
    )


def test_r3_02_bold_lead_does_not_inherit_date_from_later_current_marker():
    mentions = _extract_model_mentions(
        "**12-01 公司召开业绩说明会。** 本标的主力净流出 9.99 亿元，当日换手率 1.2%。",
        requested_as_of="2026-12-17",
        symbol="600030.SH",
    )

    assert [
        (mention["field"], mention["value_text"], mention["kind"], mention["date"])
        for mention in mentions
    ] == [("r0_net", "-9.99", "daily", None)]


def test_fffc4310_transition_binds_opening_value_to_previous_day():
    records = [
        _record("601628.SH", date, "r0_net", value, "eastmoney_direct")
        for date, value in [
            ("2026-12-10", "-0.1098"),
            ("2026-12-11", "-0.0757"),
            ("2026-12-14", "0.0692"),
            ("2026-12-15", "-0.9360"),
            ("2026-12-16", "0.2050537"),
        ]
    ]
    result = _validate(
        "资金面：主力净额由 -0.9360亿 转 +0.2051亿 → 单日修复。",
        symbol="601628.SH",
        as_of="2026-12-16",
        field="r0_net",
        value="0.2050537",
        source="eastmoney_direct",
        records=records,
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["status"] == "matched"
    assert result["model_daily"] == {"r0_net": "0.2051"}
    assert result["mismatches"] == []


def test_fffc4310_bold_lead_binds_code_prefixed_current_sentence_to_prior_day():
    records = [
        _record("601628.SH", date, "r0_net", value, "eastmoney_direct")
        for date, value in [
            ("2026-12-15", "-0.9360"),
            ("2026-12-16", "0.2050537"),
        ]
    ]
    text = "**12-15 存在方向一致的板块同步流出旁证。** 601628 当日主力净额 -0.9360亿。"
    result = _validate(
        text,
        symbol="601628.SH",
        as_of="2026-12-16",
        field="r0_net",
        value="0.2050537",
        source="eastmoney_direct",
        records=records,
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["status"] == "matched"
    assert result["mismatches"] == []


def test_06d28ef6_threshold_is_not_a_daily_reading():
    result = _validate(
        "单日主力净额绝对值突破 1.5 亿元（约为当日 3.6 倍）且方向明确 "
        "→ 资金面进入有效信号区间。"
        "当日主力净额为 -0.412753亿元。",
        symbol="002304.SZ",
        as_of="2026-12-16",
        field="r0_net",
        value="-0.412753",
        source="tushare_eastmoney_moneyflow_dc",
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["model_daily"] == {"r0_net": "-0.412753"}


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-15 股价创近期低点且成交萎缩，主力净流出 0.9360 亿元。",
        "12-15 成交额环比萎缩，当日主力净额为 -0.9360 亿元。",
    ],
)
def test_r2_historical_date_subject_is_not_rejected_by_comparison_words(text):
    records = [
        _record("601628.SH", "2026-12-15", "r0_net", "-0.9360", "eastmoney_direct"),
        _record("601628.SH", "2026-12-16", "r0_net", "0.2050537", "eastmoney_direct"),
    ]
    result = _validate(
        text,
        symbol="601628.SH",
        as_of="2026-12-16",
        field="r0_net",
        value="0.2050537",
        source="eastmoney_direct",
        records=records,
    )

    assert result["hard_guard"]["blocked"] is False
    assert result["status"] == "matched"
    assert result["mismatches"] == []


@pytest.mark.parametrize(
    ("case", "text", "field", "value"),
    [
        ("RT01", "个股总净额为 -351.90 万元（流入 17.55 亿元）。", "netamount", "-0.03519"),
        ("RT02", "本标的净流出 -351.90 万元（主力流入 17.55 亿元）。", "netamount", "-0.03519"),
        ("RT03", "个股净额为 +4171.03 万元（流入 1.20 亿元，流出 0.78 亿元）。", "netamount", "0.417103"),
        ("RT04", "本标的总净额为净流出 0.82 亿元（流入 2.10 亿元）。", "netamount", "-0.817463"),
        ("RT20", "本标的净额为 -0.03519 亿元（流出 17.58 亿元）。", "netamount", "-0.03519"),
    ],
)
def test_rt01_to_rt04_and_rt20_keep_net_amount_with_gross_parentheticals(
    case, text, field, value
):
    result = _validate(
        text,
        symbol="600941.SH",
        as_of="2026-12-17",
        field=field,
        value=value,
        source="ths_instant_snapshot",
    )

    assert result["status"] == "matched", case
    assert result["hard_guard"]["blocked"] is False


@pytest.mark.parametrize(
    "text",
    [
        "| 口径 | 数据 |\n|---|---|\n| 通信设备板块 | 本标的主力净额为 -0.82 亿元 |",
        "| 日期 | 行业 | 本标的 | 主力净额（亿元） |\n|---|---|---|---|\n| 2026-12-17 | 通信设备板块 | 本标的 | -0.82 |",
        "| 标签 | 数值 |\n|---|---|\n| 板块资金 | 个股主力净额为 -0.82 亿元 |",
    ],
)
def test_rt05_to_rt07_nearest_own_table_subject_wins(text):
    result = _validate(
        text,
        symbol="600941.SH",
        as_of="2026-12-17",
        field="r0_net",
        value="-0.817463",
        source="ths_instant_snapshot",
    )

    assert result["status"] == "matched"
    assert result["model_daily"] == {"r0_net": "-0.82"}


@pytest.mark.parametrize(
    ("case", "text"),
    [
        ("RT09", "当日主力净额绝对值超过 5.0 亿元。"),
        ("RT10", "单日主力资金净额绝对值突破 3.5 亿元。"),
    ],
)
def test_rt09_to_rt10_standalone_absolute_threshold_is_checked(case, text):
    result = _validate(
        text,
        symbol="002304.SZ",
        as_of="2026-12-16",
        field="r0_net",
        value="-0.412753",
        source="tushare_eastmoney_moneyflow_dc",
    )

    assert result["status"] == "mismatch", case
    assert result["hard_guard"]["blocked"] is True


def test_rt11_explicit_trigger_context_remains_conditional():
    result = _validate(
        "若当日主力净额绝对值超过 5.0 亿元，则触发买入信号。",
        symbol="002304.SZ",
        as_of="2026-12-16",
        field="r0_net",
        value="-0.412753",
        source="tushare_eastmoney_moneyflow_dc",
    )

    assert result["status"] == "not_checked"
    assert result["hard_guard"]["blocked"] is False


@pytest.mark.parametrize(
    ("case", "text", "as_of"),
    [
        ("RT12", "**2026年10月27日。**当日主力净额为 +0.5 亿元。", "2026-10-27"),
        ("RT13", "2026年10月27日。 当日主力净额为 +0.5 亿元。", "2026-10-30"),
        ("RT14", "（较 10月27日 高点萎缩），当日主力净额为 +0.5 亿元。", "2026-10-30"),
        ("RT15", "**2026年10月27日。**当日主力净额为 +0.5 亿元。", "2026-10-30"),
    ],
)
def test_rt12_to_rt15_date_binding_is_narrow(case, text, as_of):
    result = _validate(
        text,
        symbol="600309.SH",
        as_of=as_of,
        field="r0_net",
        value="0.5",
        source="eastmoney_direct",
    )

    assert result["status"] in {"matched", "unverifiable"}, case
    assert result["hard_guard"]["blocked"] is False


def test_rt16_transition_endpoint_converts_wan_yuan():
    result = _validate(
        "总净额由 -5000 万元转为 +9999 万元。",
        symbol="600519.SH",
        as_of="2026-12-17",
        field="netamount",
        value="0.09999",
        source="ths_instant_snapshot",
    )

    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
    assert result["mismatches"][0]["model"] == "0.9999"


def test_transition_endpoint_with_correct_wan_yuan_is_matched():
    result = _validate(
        "总净额由 -5000 万元转为 +999.9 万元。",
        symbol="600519.SH",
        as_of="2026-12-17",
        field="netamount",
        value="0.09999",
        source="ths_instant_snapshot",
    )

    assert result["status"] == "matched"
    assert result["hard_guard"]["blocked"] is False


@pytest.mark.parametrize(
    ("text", "symbol", "as_of", "field", "value", "source", "records"),
    [
        (
            "本标的同花顺总净额为净流出 9.99亿元。",
            "600941.SH",
            "2026-12-17",
            "netamount",
            "-0.817463",
            "ths_instant_snapshot",
            None,
        ),
        (
            "12-15 主力净额由前四日累计 99.99 亿转为单日 -4.64 亿。",
            "601628.SH",
            "2026-12-16",
            "r0_net",
            "0.2050537",
            "eastmoney_direct",
            [
                _record("601628.SH", "2026-12-15", "r0_net", "-0.9360", "eastmoney_direct"),
                _record("601628.SH", "2026-12-16", "r0_net", "0.2050537", "eastmoney_direct"),
            ],
        ),
        (
            "当日主力净额为 -9.99亿元。",
            "002304.SZ",
            "2026-12-16",
            "r0_net",
            "-0.412753",
            "tushare_eastmoney_moneyflow_dc",
            None,
        ),
    ],
)
def test_true_own_stock_errors_still_block(
    text, symbol, as_of, field, value, source, records
):
    result = _validate(
        text,
        symbol=symbol,
        as_of=as_of,
        field=field,
        value=value,
        source=source,
        records=records,
    )

    assert result["status"] == "mismatch"
    assert result["hard_guard"]["blocked"] is True
