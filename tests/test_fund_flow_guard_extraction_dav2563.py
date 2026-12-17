"""DAV-2563 attribution regressions from four frozen report samples."""

import pytest

from tradingagents.dataflows.fund_flow_evidence import validate_model_summary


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


def test_06d28ef6_threshold_is_not_a_daily_reading():
    result = _validate(
        "单日主力净额绝对值突破 1.5 亿元且方向明确。"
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
