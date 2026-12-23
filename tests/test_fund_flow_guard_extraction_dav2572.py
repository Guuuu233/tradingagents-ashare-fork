"""DAV-2572 attribution regressions for the 2026-12-18 mismatch samples."""

import pytest

from tradingagents.dataflows.fund_flow_evidence import (
    _extract_model_mentions,
    validate_model_summary,
)

_SOURCE = "eastmoney_individual_fund_flow"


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


_S_600905 = [
    ("2026-12-14", "0.13641147"),
    ("2026-12-15", "-0.0683386"),
    ("2026-12-16", "-0.15617998"),
    ("2026-12-17", "-0.11311529"),
    ("2026-12-18", "-0.81096151"),
]

_S_600690 = [
    ("2026-12-14", "1.2995"),
    ("2026-12-15", "0.4284"),
    ("2026-12-16", "-0.4671"),
    ("2026-12-17", "0.61193066"),
    ("2026-12-18", "0.3337"),
]

_S_300760 = [
    ("2026-12-14", "-0.15973324"),
    ("2026-12-15", "0.29279672"),
    ("2026-12-16", "-0.98011236"),
    ("2026-12-17", "-0.45839532"),
    ("2026-12-18", "-0.63471392"),
]

_S_600048 = [
    ("2026-12-14", "-0.42437027"),
    ("2026-12-15", "-0.03833003"),
    ("2026-12-16", "0.7354009"),
    ("2026-12-17", "0.74374877"),
    ("2026-12-18", "0.26445115"),
]

_S_000002 = [
    ("2026-12-14", "0.33778253"),
    ("2026-12-15", "-1.00972144"),
    ("2026-12-16", "-0.48811072"),
    ("2026-12-17", "0.59815789"),
    ("2026-12-18", "0.70066932"),
]


# ---------------------------------------------------------------------------
# 1. 7af4156a (600905.SH): magnitude jump phrasing + prior-4-day parenthetical
# ---------------------------------------------------------------------------


def test_7af4156a_magnitude_jump_and_prior_four_days_pass():
    text = (
        "### 1.1 单日与五日主力净额序列（口径：`r0_net`，单位：亿元）\n"
        "- 12-15至12-17 三个交易日净流出规模均在 **0.07–0.16亿元** 的较小量级区间；"
        "**12-18 为量级跃变日**（由0.1亿元量级跳至0.8亿元量级）。\n"
        "12-18 主力净额 **-0.8110亿元**（单源、可信度中等偏低）"
        "与前四日（累计约-0.20亿元）形成**量级跃变**；"
        "5日累计净流出 -1.0122亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600905.SH"
    )
    assert not any(m["value_text"] in {"0.1", "0.8"} for m in mentions)

    prior = [m for m in mentions if m["value_text"] == "-0.2"]
    assert len(prior) == 1
    assert prior[0]["kind"] == "interval"
    assert prior[0]["window_days"] == 4
    assert prior[0]["prior_total"] is True
    assert prior[0]["date"] == "2026-12-18"

    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

@pytest.mark.parametrize(
    "text, expected_kind",
    [
        (
            "### 1.1 单日与五日主力净额序列（口径：`r0_net`，单位：亿元）\n"
            "- 12-18 为量级跃变日（由0.1亿元量级跳至0.8亿元量级）。\n"
            "12-18 主力净额 **-0.9999亿元**。",
            "daily",
        ),
        (
            "12-18 主力净额 **-0.8110亿元**与前四日（累计约-0.99亿元）形成量级跃变。",
            "interval",
        ),
        (
            "12-18 主力净额 **-0.8110亿元**，5日累计主力净流出 -0.20亿元。",
            "interval",
        ),
        (
            "12-18 主力净额 **-0.8110亿元**，主力净额较前一日的 -0.99亿元放大。",
            "previous",
        ),
    ],
    ids=["wrong_daily_with_magnitude", "wrong_prior_4d", "wrong_5d_cum", "wrong_prev_day"],
)
def test_7af4156a_real_errors_still_blocked(text, expected_kind):
    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905)
    assert res["hard_guard"]["blocked"] is True
    assert any(m.get("kind") == expected_kind for m in res["mismatches"])


# ---------------------------------------------------------------------------
# 2. b56124ec (600690.SH): non-cumulative N-day colon header over single date
# ---------------------------------------------------------------------------


def test_b56124ec_non_cumulative_header_keeps_single_date():
    text = (
        "- **近两日的背离式流入**：12-17 价格继续收跌至23.21，"
        "主力净额仍为 +0.6119 亿元（**价格下行、资金净流入**）；"
        "12-18 缩量至20日均量54.6%的背景下，主力净额 +0.3337 亿元，价格收于日内最高。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600690.SH"
    )
    m_1217 = [m for m in mentions if m["value_text"] == "0.6119"]
    assert len(m_1217) == 1
    assert m_1217[0]["kind"] == "dated"
    assert m_1217[0]["date"] == "2026-12-17"
    assert m_1217[0]["window_days"] is None

    res = _validate(text, symbol="600690.SH", as_of="2026-12-18", series=_S_600690)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

@pytest.mark.parametrize(
    "text, expected_kind",
    [
        (
            "- **近两日的背离式流入**：12-17 价格继续收跌至23.21，"
            "主力净额仍为 +0.9999 亿元。",
            "dated",
        ),
        (
            "- **近两日累计**：12-17 主力净流入 +0.6119 亿元。",
            "interval",
        ),
        (
            "- **近两日合计**：12-17 主力净流入 +0.6119 亿元。",
            "interval",
        ),
    ],
    ids=["wrong_dated_under_header", "cumulative_header_kept", "total_header_kept"],
)
def test_b56124ec_real_errors_and_cumulative_headers_blocked(text, expected_kind):
    res = _validate(text, symbol="600690.SH", as_of="2026-12-18", series=_S_600690)
    assert res["hard_guard"]["blocked"] is True
    assert any(m.get("kind") == expected_kind for m in res["mismatches"])


# ---------------------------------------------------------------------------
# 3. d30105f2 (300760.SZ): Shenwan L1 industry name without 板块/行业 suffix
# ---------------------------------------------------------------------------


def test_d30105f2_shenwan_l1_industry_excluded_without_suffix():
    text = (
        "### 5.1 板块资金事实（引用阶段一宏观数据）\n"
        "- 12/15医药生物主力资金净流出约20.24亿元，与12/18医疗器械微弱净流入形成对照，"
        "板块处于“退潮后的弱承接/止跌试探”背景。\n"
        "- 本标的 12/15 主力净流入 +0.2928 亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="300760.SZ"
    )
    assert not any(m["value_text"] == "-20.24" for m in mentions)

    res = _validate(text, symbol="300760.SZ", as_of="2026-12-18", series=_S_300760)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

@pytest.mark.parametrize(
    "text",
    [
        "- 12/15 食品饮料主力资金净流出约 12.34 亿元。",
        "- 12/15 计算机主力净流入 8.88 亿元。",
        "- 12/15 房地产主力资金净流出约 5.67 亿元。",
        "- 12/15 煤炭主力资金净流出约 4.56 亿元。",
    ],
    ids=["食品饮料", "计算机", "房地产", "煤炭"],
)
def test_other_shenwan_l1_names_excluded_when_flow_subject(text):
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="300760.SZ"
    )
    assert not mentions


@pytest.mark.parametrize(
    "text, symbol, series",
    [
        ("300760.SZ 12/15 主力资金净流出约 20.24 亿元。", "300760.SZ", _S_300760),
        ("迈瑞医疗属于医药生物，12/15 主力净流出 9.99 亿元。", "300760.SZ", _S_300760),
        (
            "招商银行主力净流出 9.99 亿元。",
            "600036.SH",
            [("2026-12-18", "0.50")],
        ),
    ],
    ids=["explicit_code", "industry_in_prev_clause", "bank_company_name"],
)
def test_d30105f2_real_stock_claims_still_blocked(text, symbol, series):
    res = _validate(text, symbol=symbol, as_of="2026-12-18", series=series)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


# ---------------------------------------------------------------------------
# 4. 82d38b3e (600048.SH): falsification threshold with 规模**大于...** → 作废
# ---------------------------------------------------------------------------


def test_82d38b3e_falsification_threshold_skipped():
    text = (
        "**（3）预警条件（资金侧）**\n"
        "- 主力净额单日转负且流出规模"
        "**大于 12-16 至 12-18 三日流入均值（约 0.58 亿）的 1.5 倍（≈0.87 亿）** "
        "→ 定性为流入被全额回吐，候选假设作废。\n"
        "12-16 至 12-18 三日主力净额合计 +1.7436 亿元。"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600048.SH"
    )
    assert not any(m["value_text"] == "0.87" for m in mentions)

    res = _validate(text, symbol="600048.SH", as_of="2026-12-18", series=_S_600048)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

@pytest.mark.parametrize(
    "text",
    [
        "12-16 至 12-18 三日主力净额合计为 +0.87 亿元。",
        "12-18 主力净额单日转负且流出规模大于 0.87 亿元。",
    ],
    ids=["wrong_3d_interval", "factual_bound_without_arrow"],
)
def test_82d38b3e_real_errors_still_blocked(text):
    res = _validate(text, symbol="600048.SH", as_of="2026-12-18", series=_S_600048)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


# ---------------------------------------------------------------------------
# 5. adefcd39 (000002.SZ): fullwidth tilde ～ segment cumulative range
# ---------------------------------------------------------------------------


def test_adefcd39_fullwidth_tilde_segment_cumulative_passes():
    text = (
        "### 1.1 单日与五日主力净额序列（口径：`r0_net`，单位：亿元）\n"
        "**分段累计（精确加总）：**\n"
        "- 12-14～12-15：**-0.6719 亿元**\n"
        "- 12-15～12-16（连续流出段）：**-1.4978 亿元**\n"
        "- 12-16～12-18（连续三日）：**+0.8108 亿元**\n"
        "- 12-17～12-18（连续两日净流入）：**+1.2988 亿元**\n"
    )
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="000002.SZ"
    )
    seg = [m for m in mentions if m["value_text"] == "-0.6719"]
    assert len(seg) == 1
    assert seg[0]["kind"] == "interval"
    assert seg[0]["explicit_range"] is True
    assert seg[0]["window_start"] == "2026-12-14"
    assert seg[0]["date"] == "2026-12-15"

    res = _validate(text, symbol="000002.SZ", as_of="2026-12-18", series=_S_000002)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

@pytest.mark.parametrize(
    "text, expected_kind",
    [
        (
            "### 1.1 单日与五日主力净额序列（口径：`r0_net`，单位：亿元）\n"
            "**分段累计（精确加总）：**\n"
            "- 12-14～12-15：**-0.9999 亿元**",
            "interval",
        ),
        (
            "### 1.1 单日与五日主力净额序列（口径：`r0_net`，单位：亿元）\n"
            "- 12-15：**-0.6719 亿元**",
            "dated",
        ),
    ],
    ids=["wrong_segment_sum", "wrong_single_day"],
)
def test_adefcd39_real_errors_still_blocked(text, expected_kind):
    res = _validate(text, symbol="000002.SZ", as_of="2026-12-18", series=_S_000002)
    assert res["hard_guard"]["blocked"] is True
    assert any(m.get("kind") == expected_kind for m in res["mismatches"])


# ---------------------------------------------------------------------------
# 6. DAV-2573 rework regressions: ADV01-ADV11, P1-P3, P10
# ---------------------------------------------------------------------------


_S_600905_6D = [("2026-12-11", "1.0000"), *_S_600905]


@pytest.mark.parametrize(
    "text",
    [
        "12-18 综合主力资金净流出 -9.99 亿元。",
        "本标的 12-18 综合主力净额 -9.99 亿元。",
        "- 综合主力净流出 9.99 亿元。",
        "分单内部存在双向撮合分歧，综合主力净额汇总项录得 -9.99 亿元。",
    ],
    ids=["ADV01", "ADV02", "ADV03", "P1"],
)
def test_dav2573_zonghe_not_treated_as_industry_subject(text):
    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


@pytest.mark.parametrize(
    "text",
    [
        "虽受医药生物主力资金净流出拖累但本标的当日主力净流入 +9.99 亿元。",
        "医药生物主力资金净流出背景下个股主力净流入 +9.99 亿元。",
        "12-18 电子主力净流出拖累下本股主力净流出 -9.99 亿元。",
        "| 项目 | 内容 |\n|---|---|\n| 板块协同 | 银行净流入+39.15亿 vs 个股主力净流出-9.99亿 |",
    ],
    ids=["ADV04", "ADV05", "ADV06", "P2"],
)
def test_dav2573_sw_industry_respects_nearest_own_subject(text):
    res = _validate(text, symbol="300760.SZ", as_of="2026-12-18", series=_S_300760)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


@pytest.mark.parametrize(
    "text",
    [
        "12-18 当日主力净流出 9.99 亿元量级。",
        "12-18 主力净流出由 0.1 亿元量级跳至 9.99 亿元。",
        "12-18 主力净额由 0.1 亿元量级跳至 -9.99 亿元。",
    ],
    ids=["ADV10", "ADV11", "P10"],
)
def test_dav2573_magnitude_does_not_drop_exact_endpoint_or_standalone(text):
    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


def test_dav2573_magnitude_transition_both_sides_still_skipped():
    text = "12-18 为量级跃变日（由0.1亿元量级跳至0.8亿元量级）。"
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600905.SH"
    )
    assert not any(m["value_text"] in {"0.1", "0.8", "-0.1", "-0.8"} for m in mentions)


@pytest.mark.parametrize(
    "text",
    [
        "### 支撑失效与资金复盘\n- 当日主力净额流出规模超过 9.99 亿元。",
        "### 候选作废后的当日实测\n- 12-18 当日主力净额单日流出规模大于 9.99 亿元。",
        "12-18 主力净额单日转负且流出规模大于 9.99 亿元。",
    ],
    ids=["ADV07", "ADV08", "ADV09"],
)
def test_dav2573_invalidation_heading_does_not_suppress_daily_fact(text):
    res = _validate(text, symbol="600048.SH", as_of="2026-12-18", series=_S_600048)
    assert res["hard_guard"]["blocked"] is True
    assert res["mismatches"]


def test_dav2573_p3_cutoff_anchor_before_prior_four_days_no_double_shift():
    text = "截至 12-17 前四日累计主力净流出 -0.20 亿元。"
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600905.SH"
    )
    assert len(mentions) == 1
    assert mentions[0]["kind"] == "interval"
    assert mentions[0]["window_days"] == 4
    assert mentions[0]["date"] == "2026-12-17"
    assert mentions[0]["prior_total"] is False

    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905_6D)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []

def test_dav2573_cutoff_with_prior_amount_still_shifts_prior_four_days():
    text = "截至 12-18 主力净额 -0.8110亿元与前四日（累计约-0.20亿元）形成量级跃变。"
    mentions = _extract_model_mentions(
        text, requested_as_of="2026-12-18", symbol="600905.SH"
    )
    prior = [m for m in mentions if m["value_text"] == "-0.2"]
    assert len(prior) == 1
    assert prior[0]["prior_total"] is True
    assert prior[0]["date"] == "2026-12-18"

    res = _validate(text, symbol="600905.SH", as_of="2026-12-18", series=_S_600905_6D)
    assert res["hard_guard"]["blocked"] is False
    assert res["status"] == "matched"
    assert res["mismatches"] == []
