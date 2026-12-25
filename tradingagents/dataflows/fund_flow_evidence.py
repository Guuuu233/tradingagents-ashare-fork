"""Structured fund-flow evidence, source alignment, and arithmetic checks."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, DecimalException, InvalidOperation
import re
from typing import Any, Iterable, Mapping


YI = Decimal("100000000")
DEFAULT_WINDOW_DAYS = 5
NEW_ALGORITHM_GROUP = "new_algorithm_group"
LEGACY_WEB_ALGORITHM = "legacy_web_algorithm"
UNKNOWN_ALGORITHM_GROUP = "unknown_algorithm_group"
DEFAULT_RELATIVE_DISPERSION = Decimal("0.20")
_EPSILON = Decimal("0.0000000001")

_MAIN_FORCE_FIELDS = ("r0_in", "r0_out", "r0", "r0_net")
_FIELD_ORDER = ("r0_net", "r0", "r0_in", "r0_out", "netamount")
_FIELD_ALIASES = {
    "主力净流入-净额": "r0_net",
    "主力净流入净额": "r0_net",
    "主力净流入": "r0_net",
    "主力净额": "r0_net",
    "主力净额(元)": "r0_net",
    "主力流入": "r0_in",
    "主力流入额": "r0_in",
    "主力资金流入": "r0_in",
    "主力流出": "r0_out",
    "主力流出额": "r0_out",
    "主力资金流出": "r0_out",
    "净额": "netamount",
    "净流入额": "netamount",
    "总净额": "netamount",
    "总净流入": "netamount",
}
_COMPONENT_ALIASES = {
    "特大单净流入": "super_large_net",
    "特大单": "super_large_net",
    "超大单净流入": "super_large_net",
    "超大单": "super_large_net",
    "大单净流入": "large_net",
    "大单": "large_net",
}
_FIELD_SEMANTICS = {
    "r0_in": "主力流入（官方主力口径）",
    "r0_out": "主力流出（官方主力口径）",
    "r0": "主力资金值（官方主力口径）",
    "r0_net": "主力净额（负值表示净流出）",
    "netamount": "总净额（负值表示净流出）",
}
_COMPONENT_SEMANTICS = {
    "super_large_net": "特大单净额（主力组成项，负值表示净流出）",
    "large_net": "大单净额（主力组成项，负值表示净流出）",
    # ``lg_net`` carries an official 大单净流入额 field (e.g. Tushare
    # moneyflow_dc/moneyflow_ths ``buy_lg_amount``). It lacks the 超大单
    # component, so it is NOT 主力净额 and must never be aliased into
    # ``r0_net``; large-order vs large-order comparisons stay on this field.
    "lg_net": "大单净额（大单口径，不含超大单分量）",
}
_FIELD_CATEGORIES = {
    **{field: "main_force" for field in _MAIN_FORCE_FIELDS},
    "netamount": "total",
    "lg_net": "large_order",
}
_AMOUNT_RE = re.compile(
    r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*"
    r"(万亿|亿元|万元|亿|万|元)?\s*$"
)


class FundFlowText(str):
    """Prompt-compatible text carrying structured fund-flow evidence."""

    def __new__(
        cls,
        value: str,
        *,
        evidence: Iterable[Mapping[str, Any]] = (),
        evidence_meta: Mapping[str, Any] | None = None,
    ):
        obj = super().__new__(cls, value)
        obj.fund_flow_evidence = [dict(item) for item in evidence]
        obj.fund_flow_evidence_meta = dict(evidence_meta or {})
        return obj


def decimal_value(value: Any) -> Decimal | None:
    """Parse a finite decimal from provider/model input."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _as_yi(value: Any) -> Decimal | None:
    parsed = decimal_value(value)
    return None if parsed is None else parsed / YI


def _normalise_source_text(source: Any) -> str:
    return str(source or "").strip().lower().replace(" ", "_")


def infer_algorithm_group(
    source: Any,
    algorithm_group: Any = None,
) -> str:
    """Classify source identity first; metadata cannot relabel legacy/new feeds."""
    label = _normalise_source_text(source)
    source_group = UNKNOWN_ALGORITHM_GROUP
    if any(
        token in label
        for token in (
            "sina_app",
            "sina_mobile",
            "sinaapp",
            "新浪财经_app",
            "新浪财经app",
            "eastmoney",
            "em_",
            "_em",
            "dongfangcaifu",
            "东方财富",
            "ths",
            "moneyflow_dc",
            "moneyflow_ths",
            "tushare",
            "tonghuashun",
            "同花顺",
        )
    ):
        source_group = NEW_ALGORITHM_GROUP
    elif any(token in label for token in ("legacy", "web", "sina_historical")):
        source_group = LEGACY_WEB_ALGORITHM
    elif "historical" in label and "sina" in label:
        source_group = LEGACY_WEB_ALGORITHM
    elif label in {"sina", "sina_web", "sinafinance", "新浪", "新浪财经"}:
        source_group = LEGACY_WEB_ALGORITHM
    if source_group != UNKNOWN_ALGORITHM_GROUP:
        return source_group
    explicit = str(algorithm_group or "").strip()
    if explicit in {NEW_ALGORITHM_GROUP, "new_algorithm", "new"}:
        return NEW_ALGORITHM_GROUP
    if explicit in {LEGACY_WEB_ALGORITHM, "legacy_web", "legacy"}:
        return LEGACY_WEB_ALGORITHM
    return UNKNOWN_ALGORITHM_GROUP


def source_family(source: Any) -> str:
    """Return a stable family label useful in redacted evidence."""
    label = _normalise_source_text(source)
    if "sina" in label or "新浪" in label:
        return "sina_app" if any(token in label for token in ("app", "mobile")) else "sina_web"
    if any(token in label for token in ("eastmoney", "em_", "_em", "东方财富", "dongfangcaifu")):
        return "eastmoney"
    if any(token in label for token in ("ths", "tonghuashun", "同花顺")):
        return "ths"
    return label or "unknown_source"


def _unit_name(unit: Any) -> str:
    text = str(unit or "").strip().lower()
    aliases = {
        "rmb": "元",
        "cny": "元",
        "yuan": "元",
        "元": "元",
        "万": "万",
        "万元": "万元",
        "亿": "亿",
        "亿元": "亿元",
        "万亿": "万亿",
    }
    return aliases.get(text, str(unit or "").strip())


def _amount_to_yi(value: Any, unit: Any = "元") -> tuple[Decimal | None, str]:
    """Parse a number and convert it to exact 亿元 while retaining source unit."""
    text = str(value).strip() if isinstance(value, str) else ""
    match = _AMOUNT_RE.fullmatch(text) if text else None
    if match:
        number = decimal_value(match.group(1))
        source_unit = match.group(2) or _unit_name(unit)
    else:
        number = decimal_value(value)
        source_unit = _unit_name(unit)
    if number is None:
        return None, source_unit
    if not source_unit:
        return None, source_unit
    multiplier = {
        "元": Decimal("1") / YI,
        "万": Decimal("10000") / YI,
        "万元": Decimal("10000") / YI,
        "亿": Decimal("1"),
        "亿元": Decimal("1"),
        "万亿": Decimal("10000"),
    }.get(source_unit)
    if multiplier is None:
        # Unknown units cannot safely be compared or summed.
        return None, source_unit
    try:
        converted = number * multiplier
    except (DecimalException, OverflowError, ValueError):
        return None, source_unit
    if not converted.is_finite():
        return None, source_unit
    return converted, source_unit


def _row_value(row: Mapping[str, Any], field: str) -> tuple[Any, str | None]:
    """Find a canonical field in a provider row and return value plus key."""
    if field in row:
        return row.get(field), field
    for alias, canonical in _FIELD_ALIASES.items():
        if canonical == field and alias in row:
            return row.get(alias), alias
    return None, None


def _iter_rows(rows: Any) -> Iterable[Mapping[str, Any]]:
    if rows is None:
        return ()
    if hasattr(rows, "iterrows"):
        return (row.to_dict() for _, row in rows.iterrows())
    if isinstance(rows, Mapping):
        return (rows,)
    return (row for row in rows if isinstance(row, Mapping))


def _period_kind(row: Mapping[str, Any], source: Any, default: str | None) -> str:
    value = row.get("period_kind") or row.get("window_kind") or row.get("period")
    if value:
        return str(value)
    if row.get("realtime") is True or row.get("is_realtime") is True:
        return "realtime_single_day"
    label = _normalise_source_text(source)
    if "instant" in label or "snapshot" in label or "即时" in label:
        return "realtime_single_day"
    return default or "historical_daily"


def _normalise_date_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # Provider frames commonly stringify a date as ``YYYY-MM-DD 00:00:00``.
    # Keep the calendar date only so equivalent source rows align. Tushare also
    # uses compact ``YYYYMMDD`` dates, which must compare as calendar values
    # rather than lexicographic strings (especially for future-date guards).
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        text = text[:10]
    for date_format in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue
    return None


def _date_value(row: Mapping[str, Any]) -> str | None:
    for key in ("measurement_date", "date", "日期", "opendate", "trade_date", "交易日期", "as_of"):
        value = _normalise_date_text(row.get(key))
        if value:
            return value
    return None


def build_source_evidence(
    rows: Any,
    *,
    symbol: str,
    requested_as_of: str,
    retrieved_at: str | None,
    source: str,
    raw_unit: str = "元",
    algorithm_group: str | None = None,
    period_kind: str | None = None,
    window: str | None = None,
) -> list[dict[str, Any]]:
    """Normalize a source's raw fields without collapsing official semantics.

    This accepts both AkShare Chinese column names and canonical fields. Values
    are converted to exact 亿元, while the original value and unit remain in
    each record. It intentionally does not turn ``netamount`` into ``r0_net``.
    """
    group = infer_algorithm_group(source, algorithm_group)
    family = source_family(source)
    records: list[dict[str, Any]] = []
    for row in _iter_rows(rows):
        date = _date_value(row)
        as_of = str(row.get("as_of") or date or "").strip() or None
        effective_period = _period_kind(row, source, period_kind)
        effective_window = str(
            row.get("time_window") or row.get("window") or window or
            ("1d" if effective_period != "five_day_cumulative" else "5d")
        )
        record: dict[str, Any] = {
            "date": date,
            "measurement_date": date,
            "as_of": as_of,
            "requested_as_of": requested_as_of,
            "symbol": symbol,
            "source": source,
            "source_family": family,
            "algorithm_group": group,
            "source_group": group,
            "algorithm_generation": "new" if group == NEW_ALGORITHM_GROUP else group,
            "legacy_web_algorithm": group == LEGACY_WEB_ALGORITHM,
            "period_kind": effective_period,
            "time_window": effective_window,
            "window": effective_window,
            "raw_unit": _unit_name(row.get("raw_unit") or raw_unit),
            "unit": "亿元",
            "retrieved_at": retrieved_at,
            "status": "available",
        }
        field_semantics: dict[str, str] = {}
        field_categories: dict[str, str] = {}
        for field in _FIELD_ORDER:
            raw_value, raw_key = _row_value(row, field)
            if raw_key is None or raw_value is None:
                continue
            field_unit = row.get(f"{field}_unit") or row.get("unit") or raw_unit
            parsed, parsed_unit = _amount_to_yi(raw_value, field_unit)
            if parsed is None:
                continue
            record[field] = _decimal_text(parsed)
            record[f"{field}_raw"] = str(raw_value)
            record[f"{field}_raw_unit"] = parsed_unit
            field_semantics[field] = _FIELD_SEMANTICS.get(field, _COMPONENT_SEMANTICS.get(field, field))
            field_categories[field] = _FIELD_CATEGORIES.get(field, "main_force_component")
        for alias, component in _COMPONENT_ALIASES.items():
            if alias not in row or row.get(alias) is None:
                continue
            parsed, parsed_unit = _amount_to_yi(row.get(alias), row.get("unit") or raw_unit)
            if parsed is None:
                continue
            record[component] = _decimal_text(parsed)
            record[f"{component}_raw"] = str(row.get(alias))
            record[f"{component}_raw_unit"] = parsed_unit
            record.setdefault("components", {})[component] = _decimal_text(parsed)
            record.setdefault("component_semantics", {})[component] = _COMPONENT_SEMANTICS[component]
        # Structured providers may pass canonical component keys directly
        # (e.g. ``lg_net`` for Tushare ``buy_lg_amount``). They remain
        # components: comparable only to the same field, never direction.
        for component in _COMPONENT_SEMANTICS:
            if component in record or row.get(component) is None:
                continue
            parsed, parsed_unit = _amount_to_yi(
                row.get(component),
                row.get(f"{component}_unit") or row.get("unit") or raw_unit,
            )
            if parsed is None:
                continue
            record[component] = _decimal_text(parsed)
            record[f"{component}_raw"] = str(row.get(component))
            record[f"{component}_raw_unit"] = parsed_unit
            record.setdefault("components", {})[component] = _decimal_text(parsed)
            record.setdefault("component_semantics", {})[component] = _COMPONENT_SEMANTICS[component]
        components = record.get("components", {})
        if "r0_net" not in record and {"super_large_net", "large_net"}.issubset(components):
            derived = (
                decimal_value(components["super_large_net"]) or Decimal("0")
            ) + (decimal_value(components["large_net"]) or Decimal("0"))
            record["r0_net"] = _decimal_text(derived)
            record["r0_net_raw"] = f"{record['super_large_net_raw']} + {record['large_net_raw']}"
            record["r0_net_raw_unit"] = "亿元"
            field_semantics["r0_net"] = _FIELD_SEMANTICS["r0_net"]
            field_categories["r0_net"] = _FIELD_CATEGORIES["r0_net"]
            record["derived_fields"] = {"r0_net": "super_large_net + large_net"}
        # Some feeds expose one canonical field/value pair instead of columns.
        explicit_field = row.get("field") or row.get("字段")
        if explicit_field and row.get("value") is not None:
            canonical = _FIELD_ALIASES.get(str(explicit_field)) or _COMPONENT_ALIASES.get(str(explicit_field)) or str(explicit_field)
            if canonical in _FIELD_SEMANTICS:
                parsed, parsed_unit = _amount_to_yi(
                    row.get("value"), row.get("value_unit") or row.get("unit") or raw_unit
                )
                if parsed is not None:
                    record[canonical] = _decimal_text(parsed)
                    record[f"{canonical}_raw"] = str(row.get("value"))
                    record[f"{canonical}_raw_unit"] = parsed_unit
                    field_semantics[canonical] = _FIELD_SEMANTICS[canonical]
                    field_categories[canonical] = _FIELD_CATEGORIES.get(canonical, "main_force_component")
            elif canonical in _COMPONENT_SEMANTICS:
                parsed, parsed_unit = _amount_to_yi(
                    row.get("value"), row.get("value_unit") or row.get("unit") or raw_unit
                )
                if parsed is not None:
                    record[canonical] = _decimal_text(parsed)
                    record[f"{canonical}_raw"] = str(row.get("value"))
                    record[f"{canonical}_raw_unit"] = parsed_unit
                    record.setdefault("components", {})[canonical] = _decimal_text(parsed)
                    record.setdefault("component_semantics", {})[canonical] = _COMPONENT_SEMANTICS[canonical]
        # A component-only row (e.g. THS lg_net 大单口径) is still evidence;
        # it just cannot authorize a main-force direction on its own.
        if not field_semantics and not record.get("components"):
            continue
        record["field_semantics"] = field_semantics
        record["field_categories"] = field_categories
        records.append(record)
    return records


def build_ths_evidence(
    rows: Any,
    *,
    symbol: str,
    requested_as_of: str,
    retrieved_at: str | None,
    source: str = "ths_instant_snapshot",
    period_kind: str = "realtime_single_day",
) -> list[dict[str, Any]]:
    """Build new-algorithm Tonghuashun evidence, keeping ``净额`` as total net."""
    return build_source_evidence(
        rows,
        symbol=symbol,
        requested_as_of=requested_as_of,
        retrieved_at=retrieved_at,
        source=source,
        raw_unit="亿元",
        algorithm_group=NEW_ALGORITHM_GROUP,
        period_kind=period_kind,
    )


def build_sina_app_evidence(
    rows: Any,
    *,
    symbol: str,
    requested_as_of: str,
    retrieved_at: str | None,
    source: str = "sina_app_manual_calibration",
    raw_unit: str = "元",
    period_kind: str = "realtime_single_day",
) -> list[dict[str, Any]]:
    """Keep screenshot/manual App observations typed; never treat them as auto evidence."""
    records = build_source_evidence(
        rows,
        symbol=symbol,
        requested_as_of=requested_as_of,
        retrieved_at=retrieved_at,
        source=source,
        raw_unit=raw_unit,
        algorithm_group=NEW_ALGORITHM_GROUP,
        period_kind=period_kind,
    )
    for record in records:
        record["status"] = "manual_observation"
        record["manual_calibration"] = True
        record["automated_consensus_eligible"] = False
    return records


def build_em_evidence(
    frame: Any,
    *,
    symbol: str,
    requested_as_of: str,
    retrieved_at: str | None,
    source: str = "eastmoney_individual_fund_flow",
) -> list[dict[str, Any]]:
    """Build evidence from Eastmoney's main-force-only daily series.

    Eastmoney's ``主力净流入-净额`` is r0_net semantics. It is deliberately not
    copied into netamount, whose total-net semantics are unavailable here.
    """
    records = build_source_evidence(
        frame,
        symbol=symbol,
        requested_as_of=requested_as_of,
        retrieved_at=retrieved_at,
        source=source,
        raw_unit="元",
        algorithm_group=NEW_ALGORITHM_GROUP,
        period_kind="historical_daily",
        window="1d",
    )
    return records


def build_sina_evidence(
    rows: Iterable[Mapping[str, Any]],
    *,
    symbol: str,
    requested_as_of: str,
    retrieved_at: str | None,
    source: str = "sina_historical",
) -> list[dict[str, Any]]:
    """Build lossless records from the legacy Sina Web historical endpoint."""
    records: list[dict[str, Any]] = []
    for row in rows:
        date = str(row.get("opendate", "")).strip()
        if not date:
            continue
        netamount_raw = decimal_value(row.get("netamount"))
        r0_net_raw = decimal_value(row.get("r0_net"))
        if netamount_raw is None and r0_net_raw is None:
            continue
        record = {
            "date": date,
            "measurement_date": date,
            "as_of": date,
            "netamount": _decimal_text(netamount_raw / YI) if netamount_raw is not None else None,
            "r0_net": _decimal_text(r0_net_raw / YI) if r0_net_raw is not None else None,
            "netamount_raw": _decimal_text(netamount_raw),
            "r0_net_raw": _decimal_text(r0_net_raw),
            "raw_unit": "元",
            "unit": "亿元",
            "source": source,
            "source_family": "sina_web",
            "symbol": symbol,
            "requested_as_of": requested_as_of,
            "retrieved_at": retrieved_at,
            "status": "available",
            "algorithm_group": LEGACY_WEB_ALGORITHM,
            "source_group": LEGACY_WEB_ALGORITHM,
            "algorithm_generation": LEGACY_WEB_ALGORITHM,
            "legacy_web_algorithm": True,
            "period_kind": "historical_daily",
            "time_window": "1d",
            "window": "1d",
            "field_semantics": {
                "netamount": _FIELD_SEMANTICS["netamount"],
                "r0_net": _FIELD_SEMANTICS["r0_net"],
            },
            "field_categories": {
                "netamount": _FIELD_CATEGORIES["netamount"],
                "r0_net": _FIELD_CATEGORIES["r0_net"],
            },
            "netamount_semantics": _FIELD_SEMANTICS["netamount"],
            "r0_net_semantics": _FIELD_SEMANTICS["r0_net"],
        }
        records.append(record)
    return records


def build_provider_text(
    text: str,
    *,
    symbol: str,
    requested_as_of: str | None,
    source: str,
    reason: str,
    retrieved_at: str | None = None,
    algorithm_group: str | None = None,
    period_kind: str | None = None,
    field: str | None = "r0_net",
    raw_unit: str | None = "元",
    actual_as_of: str | None = None,
    failure_category: str = "source_unavailable",
) -> FundFlowText:
    """Keep formatted provider text while exposing an explicit evidence gap."""
    return FundFlowText(
        text,
        evidence=[],
        evidence_meta=build_gap_meta(
            symbol=symbol,
            requested_as_of=requested_as_of,
            source=source,
            status="unavailable",
            reason=reason,
            retrieved_at=retrieved_at,
            algorithm_group=algorithm_group,
            period_kind=period_kind,
            field=field,
            raw_unit=raw_unit,
            actual_as_of=actual_as_of,
            failure_category=failure_category,
        ),
    )


def build_gap_meta(
    *,
    symbol: str,
    requested_as_of: str | None,
    source: str,
    status: str,
    reason: str,
    retrieved_at: str | None = None,
    algorithm_group: str | None = None,
    period_kind: str | None = None,
    field: str | None = "r0_net",
    raw_unit: str | None = "元",
    actual_as_of: str | None = None,
    failure_category: str = "source_unavailable",
) -> dict[str, Any]:
    """Build explicit evidence-gap metadata without fabricating daily values."""
    group = infer_algorithm_group(source, algorithm_group)
    return {
        "symbol": symbol,
        "requested_as_of": requested_as_of,
        "source": source,
        "source_family": source_family(source),
        "algorithm_group": group,
        "source_group": group,
        "legacy_web_algorithm": group == LEGACY_WEB_ALGORITHM,
        "period_kind": period_kind,
        "field": field,
        "raw_unit": raw_unit,
        "unit": "亿元",
        "status": status,
        "direction": "blocked",
        "direction_allowed": False,
        "reason": reason,
        "failure_category": failure_category,
        "gap": f"【数据获取失败】资金流 evidence：{reason}",
        "retrieved_at": retrieved_at,
        "actual_as_of": actual_as_of,
        "as_of": actual_as_of,
    }


def _sum_field(records: Iterable[Mapping[str, Any]], field: str) -> Decimal | None:
    values = [decimal_value(record.get(field)) for record in records]
    usable = [value for value in values if value is not None]
    return sum(usable, Decimal("0")) if usable else None


def _normalise_summary_record(
    record: Mapping[str, Any],
    field: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Normalize raw amounts and dates before any cumulative arithmetic."""
    date = _date_value(record)
    if date is None:
        return None, "unparseable_date"
    normalized = dict(record)
    normalized["date"] = date
    normalized["period_kind"] = _observation_period(record)
    normalized["window"] = _observation_window(record, normalized["period_kind"])
    fields = [field] if field else ("netamount", "r0_net", "r0_in", "r0_out", "r0")
    if field and field not in record:
        explicit = _canonical_field(record.get("field") or record.get("字段"))
        if explicit == field and record.get("value") is not None:
            normalized[field] = record.get("value")
            normalized[f"{field}_unit"] = record.get("value_unit") or record.get("unit") or record.get("raw_unit")
    for candidate in fields:
        if candidate not in normalized or normalized.get(candidate) is None:
            continue
        raw_value = record.get(
            f"{candidate}_raw",
            normalized.get(candidate),
        )
        raw_unit = record.get(
            f"{candidate}_raw_unit",
            record.get(
                f"{candidate}_unit",
                normalized.get(f"{candidate}_unit", record.get("raw_unit", record.get("unit"))),
            ),
        )
        amount, parsed_unit = _amount_to_yi(raw_value, raw_unit)
        if amount is None:
            return None, f"invalid_{candidate}_unit_or_amount"
        normalized[candidate] = _decimal_text(amount)
        normalized[f"{candidate}_raw_unit"] = parsed_unit
    return normalized, None


def _summary_conflict(
    usable: list[dict[str, Any]],
    *,
    window_days: int,
    reason: str,
    invalid_records: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "window_days": window_days,
        "record_count": len(usable),
        "required_window_days": window_days,
        "status": "data_conflict",
        "data_conflict": True,
        "reason": reason,
        "invalid_records": list(invalid_records or []),
        "dates": [str(record.get("date")) for record in usable],
        "netamount": None,
        "r0_net": None,
        "unit": "亿元",
        "semantics": {
            "netamount": _FIELD_SEMANTICS["netamount"],
            "r0_net": _FIELD_SEMANTICS["r0_net"],
        },
    }


def summarize_evidence(
    records: Iterable[Mapping[str, Any]],
    *,
    window_days: int = DEFAULT_WINDOW_DAYS,
    field: str | None = None,
    source: str | None = None,
    requested_as_of: str | None = None,
) -> dict[str, Any]:
    """Compute exact daily totals without mixing sources, units, or windows."""
    usable: list[dict[str, Any]] = []
    invalid_records: list[str] = []
    requested_date = _normalise_date_text(requested_as_of) if requested_as_of else None
    for record in records:
        if not isinstance(record, Mapping) or record.get("status") != "available":
            continue
        if source is not None and str(record.get("source") or "") != str(source):
            continue
        normalized, error = _normalise_summary_record(record, field=field)
        if normalized is None:
            invalid_records.append(error or "invalid_record")
        elif requested_date and str(normalized.get("date")) > requested_date:
            # Future rows are rejected from arithmetic rather than silently
            # becoming the selected as-of for a historical report.
            continue
        else:
            usable.append(normalized)
    if invalid_records:
        return _summary_conflict(
            usable,
            window_days=window_days,
            reason="结构化 evidence 含无效日期、单位或金额，禁止累计",
            invalid_records=invalid_records,
        )
    usable.sort(key=lambda record: str(record.get("date")))
    period_kinds = {str(record.get("period_kind")) for record in usable if record.get("period_kind")}
    windows = {str(record.get("window") or record.get("time_window")) for record in usable if record.get("window") or record.get("time_window")}
    source_ids = {str(record.get("source") or "") for record in usable}
    mixed_periods = len(period_kinds) > 1 or ("five_day_cumulative" in period_kinds and len(usable) > 1)
    invalid_windows = [
        record for record in usable
        if str(record.get("window") or "1d") != "1d"
        or str(record.get("period_kind")) in {"five_day_cumulative", "five_day_aggregate"}
        or (str(record.get("period_kind")) == "realtime_single_day" and len(usable) > 1)
    ]
    if invalid_windows:
        return _summary_conflict(
            usable,
            window_days=window_days,
            reason="逐日累计窗口包含实时多日或累计 period/window，禁止跨区间相加",
        )
    if len(source_ids) > 1:
        return {
            "window_days": window_days,
            "record_count": len(usable),
            "status": "data_conflict",
            "data_conflict": True,
            "reason": "多来源记录不能直接相加，必须先按字段/日期/窗口做新算法组共识",
            "dates": [str(record.get("date")) for record in usable],
            "netamount": None,
            "r0_net": None,
            "unit": "亿元",
            "semantics": {
                "netamount": _FIELD_SEMANTICS["netamount"],
                "r0_net": _FIELD_SEMANTICS["r0_net"],
            },
        }
    if mixed_periods:
        return {
            "window_days": window_days,
            "record_count": len(usable),
            "status": "data_conflict",
            "data_conflict": True,
            "reason": "records mix real-time, historical-daily, or cumulative windows",
            "dates": [str(record.get("date")) for record in usable],
            "netamount": None,
            "r0_net": None,
            "unit": "亿元",
            "semantics": {
                "netamount": _FIELD_SEMANTICS["netamount"],
                "r0_net": _FIELD_SEMANTICS["r0_net"],
            },
        }
    selected = usable[-window_days:] if len(usable) > window_days else usable
    selected_dates = [str(record.get("date")) for record in selected]
    if len(set(selected_dates)) != len(selected_dates) or any(
        record.get("period_kind") == "five_day_cumulative" for record in selected
    ):
        return {
            "window_days": window_days,
            "record_count": len(selected),
            "status": "data_conflict",
            "data_conflict": True,
            "reason": "累计值或重复日期不能按逐日记录相加",
            "dates": selected_dates,
            "netamount": None,
            "r0_net": None,
            "unit": "亿元",
            "semantics": {
                "netamount": _FIELD_SEMANTICS["netamount"],
                "r0_net": _FIELD_SEMANTICS["r0_net"],
            },
        }
    if field is not None:
        canonical_field = _canonical_field(field) or str(field)
        netamount = _sum_field(selected, "netamount") if canonical_field == "netamount" else None
        r0_net = _sum_field(selected, "r0_net") if canonical_field == "r0_net" else None
        selected_value = _sum_field(selected, canonical_field)
        required_values_available = selected_value is not None
    else:
        canonical_field = None
        selected_value = None
        netamount = _sum_field(selected, "netamount")
        r0_net = _sum_field(selected, "r0_net")
        required_values_available = netamount is not None and r0_net is not None
    status = (
        "available"
        if len(selected) == window_days and required_values_available
        else "partial"
    )
    result = {
        "window_days": window_days,
        "record_count": len(selected),
        "required_window_days": window_days,
        "status": status,
        "data_conflict": False,
        "dates": [str(record.get("date")) for record in selected],
        "netamount": _decimal_text(netamount),
        "r0_net": _decimal_text(r0_net),
        "unit": "亿元",
        "windows": sorted(windows),
        "semantics": {
            "netamount": _FIELD_SEMANTICS["netamount"],
            "r0_net": _FIELD_SEMANTICS["r0_net"],
        },
    }
    if canonical_field is not None:
        result["selected_field"] = canonical_field
        result["selected_value"] = _decimal_text(selected_value)
        result["selected_semantics"] = _FIELD_SEMANTICS.get(canonical_field)
    return result


def _canonical_field(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in _FIELD_SEMANTICS or text in _COMPONENT_SEMANTICS:
        return text
    return _FIELD_ALIASES.get(text) or _COMPONENT_ALIASES.get(text)


def _observation_period(record: Mapping[str, Any]) -> str:
    period = record.get("period_kind") or record.get("window_kind") or record.get("period")
    if period:
        normalized = str(period).strip().lower().replace("-", "_").replace(" ", "_")
        if normalized in {"5d", "5_day", "five_day", "five_days", "five_day_total"}:
            return "five_day_cumulative"
        if normalized in {"daily", "day", "1d", "one_day"}:
            return "historical_daily"
        if normalized in {"realtime", "intraday", "intraday_snapshot", "snapshot"}:
            return "realtime_single_day"
        return normalized
    if record.get("realtime") is True or record.get("is_realtime") is True:
        return "realtime_single_day"
    return "historical_daily"


def _observation_window(record: Mapping[str, Any], period: str) -> str:
    value = record.get("time_window") or record.get("window")
    if value:
        return _normalise_window(value)
    return "5d" if period == "five_day_cumulative" else "1d"


def _observation_date(record: Mapping[str, Any]) -> str | None:
    value = _date_value(record)
    return value


def _record_observations(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    source = str(record.get("source") or "unknown_source")
    group = infer_algorithm_group(source, record.get("algorithm_group"))
    period = _observation_period(record)
    window = _observation_window(record, period)
    date = _observation_date(record)
    symbol = str(record.get("symbol") or "").strip() or None
    unit = _unit_name(record.get("unit") or record.get("raw_unit") or "亿元")
    observations: list[dict[str, Any]] = []
    explicit_field = _canonical_field(record.get("field") or record.get("字段"))
    if explicit_field is not None and record.get("value") is not None:
        fields = [(explicit_field, record.get("value"), record.get("value_unit") or unit)]
    else:
        fields = []
        for field in _FIELD_ORDER:
            value = record.get(field)
            if value is not None:
                fields.append((field, value, record.get(f"{field}_unit") or unit))
        components = record.get("components") if isinstance(record.get("components"), Mapping) else {}
        for component in _COMPONENT_SEMANTICS:
            value = record.get(component, components.get(component))
            if value is not None:
                fields.append((component, value, record.get(f"{component}_unit") or unit))
    for field, value, value_unit in fields:
        parsed, parsed_unit = _amount_to_yi(value, value_unit)
        if parsed is None:
            continue
        observations.append(
            {
                "source": source,
                "source_family": source_family(source),
                "algorithm_group": group,
                "legacy_web_algorithm": group == LEGACY_WEB_ALGORITHM,
                "symbol": symbol,
                "date": date,
                "measurement_time": record.get("measurement_time") or record.get("timestamp") or record.get("时间"),
                "period_kind": period,
                "time_window": window,
                "field": field,
                "field_category": _FIELD_CATEGORIES.get(field, "main_force_component"),
                "value": parsed,
                "value_text": _decimal_text(parsed),
                "raw_value": str(value),
                "raw_unit": record.get(f"{field}_raw_unit") or parsed_unit,
                "unit": "亿元",
                "record": dict(record),
            }
        )
    return observations


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    midpoint = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[midpoint]
    return (ordered[midpoint - 1] + ordered[midpoint]) / Decimal("2")


def _dispersion(values: list[Decimal]) -> tuple[Decimal, Decimal, Decimal]:
    median = _median(values)
    deviations = [abs(value - median) for value in values]
    mad = _median(deviations)
    relative = mad if abs(median) <= _EPSILON else mad / abs(median)
    return median, mad, relative


def _evaluate_observation_group(
    observations: list[dict[str, Any]],
    *,
    relative_dispersion_threshold: Decimal,
) -> dict[str, Any]:
    raw_values = [
        {
            "source": item["source"],
            "source_family": item["source_family"],
            "value": item["value_text"],
            "raw_value": item["raw_value"],
            "raw_unit": item["raw_unit"],
            "unit": item["unit"],
            "date": item["date"],
            "period_kind": item["period_kind"],
            "time_window": item["time_window"],
            "field": item["field"],
        }
        for item in observations
    ]
    by_source: dict[str, list[Decimal]] = {}
    source_families: dict[str, set[str]] = {}
    for item in observations:
        family = str(item.get("source_family") or source_family(item["source"]))
        source_families.setdefault(family, set()).add(item["source"])
        by_source.setdefault(family, []).append(item["value"])
    duplicate_source_conflict = any(
        len({value for value in values}) > 1 for values in by_source.values()
    )
    unique_values: list[tuple[str, Decimal]] = [
        (family, values[0])
        for family, values in by_source.items()
        if values
    ]
    if duplicate_source_conflict:
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "duplicate_source_conflict",
            "reason": "同一来源在同一日期/窗口/字段返回互相冲突的值",
            "raw_values": raw_values,
            "source_count": len(unique_values),
            "source_family_count": len(source_families),
            "source_families": {family: sorted(sources) for family, sources in source_families.items()},
            "source_values": {family: _decimal_text(values[0]) for family, values in by_source.items()},
            "direction": "blocked",
            "direction_allowed": False,
        }
    if len(unique_values) < 2:
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "insufficient_sources",
            # Same-semantic field has no comparable peer: fail closed and
            # never fall back to a cross-semantics comparison.
            "semantic_incomparable": True,
            "reason": "新算法组有效且可比来源不足，无法形成共识",
            "raw_values": raw_values,
            "source_count": len(unique_values),
            "source_family_count": len(source_families),
            "source_families": {family: sorted(sources) for family, sources in source_families.items()},
            "source_values": {source: _decimal_text(value) for source, value in unique_values},
            "direction": "blocked",
            "direction_allowed": False,
        }

    working = list(unique_values)
    outliers: list[dict[str, Any]] = []
    median, mad, relative = _dispersion([value for _, value in working])
    # A source is called an outlier only when the remaining >=2 sources form a
    # low-dispersion cluster. Otherwise the disagreement remains unexplained.
    if len(working) >= 3:
        candidate_inliers = [
            (source, value)
            for source, value in working
            if abs(value - median)
            <= max(Decimal("3") * mad, relative_dispersion_threshold * max(abs(median), _EPSILON))
        ]
        if len(candidate_inliers) >= 2:
            candidate_median, candidate_mad, candidate_relative = _dispersion(
                [value for _, value in candidate_inliers]
            )
            if candidate_relative <= relative_dispersion_threshold and len(candidate_inliers) < len(working):
                outlier_sources = {source for source, _ in working} - {
                    source for source, _ in candidate_inliers
                }
                outliers = [item for item in raw_values if item["source"] in outlier_sources]
                working = candidate_inliers
                median, mad, relative = candidate_median, candidate_mad, candidate_relative

    if relative > relative_dispersion_threshold:
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "unexplained_dispersion",
            "reason": "新算法组同字段已对齐，但离散度超过阈值且无法解释",
            "raw_values": raw_values,
            "source_count": len(unique_values),
            "contributing_sources": [source for source, _ in working],
            "source_values": {source: _decimal_text(value) for source, value in unique_values},
            "median": _decimal_text(median),
            "mad": _decimal_text(mad),
            "relative_dispersion": _decimal_text(relative),
            "relative_dispersion_threshold": _decimal_text(relative_dispersion_threshold),
            "outliers": outliers,
            "direction": "blocked",
            "direction_allowed": False,
        }

    direction = "neutral"
    if field := observations[0].get("field"):
        if field == "r0_out":
            # r0_out is an amount flowing out: a positive consensus is outflow.
            if median > 0:
                direction = "outflow"
            elif median < 0:
                direction = "inflow"
        elif median > 0:
            direction = "inflow"
        elif median < 0:
            direction = "outflow"
    elif median > 0:
        direction = "inflow"
    elif median < 0:
        direction = "outflow"
    return {
        "status": "consensus",
        "data_conflict": False,
        "reason_code": "low_dispersion_consensus",
        "reason": "新算法组同字段、同日期/窗口已对齐并形成低离散度共识",
        "raw_values": raw_values,
        "source_count": len(unique_values),
        "source_family_count": len(source_families),
        "source_families": {family: sorted(sources) for family, sources in source_families.items()},
        "contributing_sources": [source for source, _ in working],
        "source_values": {source: _decimal_text(value) for source, value in unique_values},
        "median": _decimal_text(median),
        "mad": _decimal_text(mad),
        "relative_dispersion": _decimal_text(relative),
        "relative_dispersion_threshold": _decimal_text(relative_dispersion_threshold),
        "outliers": outliers,
        "consensus_value": _decimal_text(median),
        "direction": direction,
        "direction_allowed": True,
    }


def _direction_for_field(field: str, value: Decimal) -> str:
    """Map a signed amount to a flow direction using the field's semantics."""
    if field == "r0_out":
        # r0_out is an outflow amount, unlike net fields where a negative value
        # denotes outflow.
        return "outflow" if value > 0 else "inflow" if value < 0 else "neutral"
    return "inflow" if value > 0 else "outflow" if value < 0 else "neutral"


# Lower numbers are higher priority.  The order is deliberately explicit so
# adding a provider cannot silently change which source drives a direction.
_SOURCE_PRIORITY = {
    "eastmoney_direct": 1,
    "tushare_eastmoney_moneyflow_dc": 2,
    "tushare.moneyflow_dc": 2,
    "moneyflow_dc": 2,
    "eastmoney_individual_fund_flow": 3,
    "tushare_ths_moneyflow_ths": 4,
    "tushare.moneyflow_ths": 4,
    "moneyflow_ths": 4,
    "ths_instant_snapshot": 5,
}


def _source_priority(source: Any, algorithm_group: str) -> int:
    """Return a stable source rank while keeping legacy last."""
    label = _normalise_source_text(source)
    for name, rank in _SOURCE_PRIORITY.items():
        if label == name or label.endswith(f"_{name}") or name in label:
            return rank
    if algorithm_group == LEGACY_WEB_ALGORITHM:
        return 7
    if algorithm_group == NEW_ALGORITHM_GROUP:
        return 6
    return 99


def _normalise_window(value: Any) -> str:
    text = str(value or "1d").strip().lower().replace(" ", "")
    return {
        "1day": "1d",
        "1_day": "1d",
        "daily": "1d",
        "day": "1d",
        "5day": "5d",
        "5_day": "5d",
    }.get(text, text)


def _field_semantics_are_valid(record: Mapping[str, Any], field: str) -> bool:
    """Reject an explicitly mislabeled field, but accept canonical fields."""
    semantics = record.get("field_semantics")
    explicit = semantics.get(field) if isinstance(semantics, Mapping) else None
    if explicit is None:
        explicit = record.get(f"{field}_semantics")
    if explicit is None:
        # Direction selection requires an auditable semantic declaration; raw
        # field names alone are not proof that a vendor uses the same metric.
        explicit = record.get("upstream_field_semantics")
        if explicit is None:
            return False
    text = str(explicit).strip().lower()
    if not text:
        return False
    if field == "netamount":
        if any(token in text for token in ("净利润", "净资产", "净负债", "净利")):
            return False
        return (
            "净" in text
            and ("资金" in text or "总" in text)
            and ("流入" in text or "流出" in text or "净额" in text)
            and "主力" not in text
        )
    if field == "r0_net":
        # r0_net is strictly 主力净额 (= 超大单 + 大单). A pure 大单口径
        # declaration lacks the 超大单 component and must fail closed
        # instead of being放行 as a main-force field.
        if not (
            "主力" in text
            and "净" in text
            and ("流入" in text or "流出" in text or "净额" in text)
        ):
            return False
        if "大单" in text and "超大单" not in text and "特大单" not in text:
            return False
        return True
    if field == "r0_in":
        return "主力" in text and "流入" in text and "净" not in text
    if field == "r0_out":
        return "主力" in text and "流出" in text and "净" not in text
    if field == "r0":
        return "主力" in text and ("资金" in text or "值" in text)
    return False


def _selection_fields(
    record: Mapping[str, Any], field: str | None
) -> list[tuple[str, Any, str | None]]:
    """Extract canonical candidate fields without combining their semantics."""
    requested_field = _canonical_field(field) if field else None
    explicit_field = _canonical_field(record.get("field") or record.get("字段"))
    if explicit_field is not None and record.get("value") is not None:
        if requested_field and explicit_field != requested_field:
            return []
        return [
            (
                explicit_field,
                record.get("value"),
                record.get("value_unit")
                or record.get(f"{explicit_field}_unit")
                or record.get("unit")
                or record.get("raw_unit"),
            )
        ]
    if field and requested_field is None:
        return []
    ordered = [requested_field] if requested_field else list(_FIELD_ORDER)
    candidates: list[tuple[str, Any, str | None]] = []
    for candidate in ordered:
        if not candidate:
            continue
        value, _ = _row_value(record, candidate)
        if value is not None:
            # ``unit`` describes normalized provider values. A field-specific
            # unit is only used when one was explicitly supplied for that value.
            value_unit = record.get(f"{candidate}_unit") or record.get("unit") or record.get("raw_unit")
            candidates.append((candidate, value, value_unit))
    return candidates


def _selection_candidate(
    record: Mapping[str, Any],
    *,
    field: str | None,
    symbol: str | None,
    requested_as_of: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate one structured record for source-priority selection."""
    if not isinstance(record, Mapping):
        return None, "record_not_object"
    source = str(record.get("source") or "").strip()
    if not source:
        return None, "source_missing"
    group = infer_algorithm_group(source, record.get("algorithm_group"))
    if group not in {NEW_ALGORITHM_GROUP, LEGACY_WEB_ALGORITHM}:
        return None, "algorithm_group_unknown"
    if record.get("status") != "available":
        return None, f"status_{record.get('status') or 'missing'}"
    if record.get("automated_consensus_eligible", True) is False or record.get("manual_calibration"):
        return None, "manual_or_ineligible"
    record_symbol = str(record.get("symbol") or "").strip()
    if symbol and record_symbol.upper() != str(symbol).strip().upper():
        return None, "symbol_mismatch"
    if not record_symbol:
        return None, "symbol_missing"
    measurement_keys = (
        "measurement_date",
        "date",
        "日期",
        "opendate",
        "trade_date",
        "交易日期",
    )
    if not any(record.get(key) not in (None, "") for key in measurement_keys):
        return None, "date_missing_or_invalid"
    date = _date_value(record)
    if not date:
        return None, "date_missing_or_invalid"
    requested = _normalise_date_text(requested_as_of) if requested_as_of else None
    if requested_as_of and not requested:
        return None, "requested_as_of_invalid"
    if requested and date > requested:
        return None, "future_date"
    source_label = _normalise_source_text(source)
    if requested and (
        source_label.startswith("tushare")
        or source_label in {"moneyflow_dc", "moneyflow_ths"}
        or source_label == "ths_instant_snapshot"
    ) and date != requested:
        return None, "date_mismatch"
    period = _observation_period(record)
    window = _normalise_window(_observation_window(record, period))
    if period not in {"historical_daily", "realtime_single_day"}:
        return None, "period_not_daily"
    if window != "1d":
        return None, "window_not_daily"

    candidates: list[dict[str, Any]] = []
    for candidate_field, value, value_unit in _selection_fields(record, field):
        if candidate_field not in _FIELD_SEMANTICS:
            # Components remain in raw evidence, but cannot independently
            # authorize a main-force direction without a canonical net field.
            continue
        if not _field_semantics_are_valid(record, candidate_field):
            continue
        amount, parsed_unit = _amount_to_yi(value, value_unit)
        if amount is None:
            continue
        candidates.append(
            {
                "source": source,
                "source_family": source_family(source),
                "algorithm_group": group,
                "requested_as_of": requested,
                "legacy_web_algorithm": group == LEGACY_WEB_ALGORITHM,
                "symbol": record_symbol,
                "date": date,
                "period_kind": period,
                "time_window": window,
                "field": candidate_field,
                "field_category": _FIELD_CATEGORIES.get(candidate_field, "main_force_component"),
                "value": amount,
                "value_text": _decimal_text(amount),
                "raw_value": str(record.get(f"{candidate_field}_raw", value)),
                "raw_unit": (
                    record.get(f"{candidate_field}_raw_unit")
                    or record.get("raw_unit")
                    or parsed_unit
                ),
                "unit": "亿元",
                "record": dict(record),
            }
        )
    if not candidates:
        # Distinguish an invalid field/unit from a structurally valid record so
        # the rejected-source chain remains useful to operators.
        return None, "field_semantics_or_value_invalid"
    candidate_names = {candidate["field"] for candidate in candidates}
    if {"r0_in", "r0_out"}.issubset(candidate_names) and not (
        {"r0_net", "r0", "netamount"} & candidate_names
    ):
        return None, "inflow_outflow_not_net"
    return candidates[0], None


def _selection_group_summary(
    candidates: list[dict[str, Any]],
    *,
    rank: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate one source/field group and select requested/latest daily row."""
    if not candidates:
        return None, "no_candidates"
    source = candidates[0]["source"]
    field = candidates[0]["field"]
    periods = {item["period_kind"] for item in candidates}
    windows = {item["time_window"] for item in candidates}
    if len(periods) != 1 or len(windows) != 1:
        return None, "mixed_period_or_window"
    by_date: dict[str, dict[str, Any]] = {}
    for item in candidates:
        previous = by_date.get(item["date"])
        if previous is not None and previous["value"] != item["value"]:
            return None, "duplicate_date_conflict"
        by_date[item["date"]] = item
    ordered = [by_date[key] for key in sorted(by_date)][-DEFAULT_WINDOW_DAYS:]
    if candidates[0]["period_kind"] == "realtime_single_day" and len(ordered) != 1:
        return None, "realtime_multiple_dates"

    selected = ordered[-1]
    day_value = selected["value"]
    day_direction = _direction_for_field(field, day_value)

    five_day_summary = None
    if len(ordered) > 1:
        try:
            cum_val = sum((item["value"] for item in ordered), Decimal("0"))
            five_day_summary = {
                "value": _decimal_text(cum_val),
                "direction": _direction_for_field(field, cum_val),
                "window_days": len(ordered),
                "time_window": f"{len(ordered)}d" if len(ordered) != 5 else "5d",
                "period_kind": "five_day_aggregate" if len(ordered) == 5 else f"{len(ordered)}_day_aggregate",
                "dates": [item["date"] for item in ordered],
                "field": field,
                "unit": "亿元",
            }
        except (DecimalException, OverflowError, ValueError):
            five_day_summary = None

    selected_records = [
        {
            "source": item["source"],
            "source_family": item["source_family"],
            "algorithm_group": item["algorithm_group"],
            "field": item["field"],
            "value": item["value_text"],
            "raw_value": item["raw_value"],
            "raw_unit": item["raw_unit"],
            "unit": item["unit"],
            "date": item["date"],
            "as_of": item["date"],
            "requested_as_of": item["record"].get("requested_as_of"),
            "retrieved_at": item["record"].get("retrieved_at"),
            "symbol": item["symbol"],
            "status": "available",
            "period_kind": item["period_kind"],
            "time_window": item["time_window"],
        }
        for item in ordered
    ]
    summary_data = {
        "source": source,
        "source_family": selected["source_family"],
        "algorithm_group": selected["algorithm_group"],
        "legacy_web_algorithm": bool(selected["legacy_web_algorithm"]),
        "field": field,
        "value": _decimal_text(day_value),
        "direction": day_direction,
        "fallback_rank": rank,
        "as_of": selected["date"],
        "window_days": 1,
        "period_kind": selected["period_kind"],
        "time_window": "1d",
        "records": selected_records,
        "source_values": {item["date"]: item["value_text"] for item in ordered},
    }
    if five_day_summary is not None:
        summary_data["five_day_summary"] = five_day_summary
        summary_data["summary_5d"] = five_day_summary
    return summary_data, None


def score_large_order_reference_credibility(
    records: Iterable[Mapping[str, Any]],
    price_change: Decimal | float | str | None = None,
) -> dict[str, Any]:
    """Score large-order / main-force reference credibility across multiple sources.

    Platform main force is a statistical large-order proxy, not account-level truth.
    - >=2 sources concordant in direction -> high credibility (偏高)
    - single source -> medium-low credibility (中等偏低) + single_source=True
    - >=2 sources divergent in direction -> low credibility (偏低) + divergence=True + divergence details
    - weak weighting with price change (optional, never absolute)
    """
    r0_items: list[Mapping[str, Any]] = []
    for r in records or ():
        if not isinstance(r, Mapping):
            continue
        val = r.get("r0_net")
        if val is None and r.get("field") == "r0_net":
            val = r.get("value")
        if val is None:
            # 大单口径 (lg_net) corroborates direction only; it is never
            # averaged into the 主力 r0_net value itself.
            val = r.get("lg_net")
            if val is None and r.get("field") == "lg_net":
                val = r.get("value")
        if val is not None and decimal_value(val) is not None:
            r0_items.append(r)

    sources_seen: set[str] = set()
    unique_sources: list[dict[str, Any]] = []
    for item in r0_items:
        src = str(item.get("source") or item.get("source_family") or "unknown")
        raw_val = item.get("r0_net")
        if raw_val is None:
            raw_val = item.get("lg_net")
        if raw_val is None:
            raw_val = item.get("value")
        val = decimal_value(raw_val)
        direction = item.get("direction")
        if direction not in {"inflow", "outflow", "neutral"}:
            if val is not None:
                direction = "inflow" if val > 0 else ("outflow" if val < 0 else "neutral")
            else:
                direction = "neutral"
        if src not in sources_seen:
            sources_seen.add(src)
            unique_sources.append({
                "source": src,
                "source_family": item.get("source_family"),
                "value": _decimal_text(val),
                "direction": direction,
                "raw_item": item,
            })

    source_count = len(unique_sources)
    source_directions = {s["source"]: s["direction"] for s in unique_sources}
    source_values = {s["source"]: s["value"] for s in unique_sources}

    pc_val = decimal_value(price_change) if price_change is not None else None

    if source_count == 0:
        return {
            "credibility": "low",
            "credibility_score": 0.20,
            "credibility_level": "偏低",
            "credibility_reason": "无有效大单/主力统计口径数据，仅作旁证参考",
            "single_source": True,
            "divergence": False,
            "reference_only": True,
            "source_count": 0,
            "source_directions": {},
            "source_values": {},
            "price_aligned": None,
        }

    if source_count == 1:
        base_score = Decimal("0.50")
        reason = "单数据源提供大单/主力统计口径，缺乏交叉印证，参考可信度中等偏低"
        aligned = None
        s0_dir = unique_sources[0]["direction"]
        if pc_val is not None and pc_val != 0:
            if (s0_dir == "inflow" and pc_val > 0) or (s0_dir == "outflow" and pc_val < 0):
                base_score += Decimal("0.05")
                reason += "；与当日行情同向弱共振"
                aligned = True
            else:
                base_score -= Decimal("0.05")
                reason += "；与当日行情存在背离"
                aligned = False
        return {
            "credibility": "medium_low",
            "credibility_score": float(base_score),
            "credibility_level": "中等偏低",
            "credibility_reason": reason,
            "single_source": True,
            "divergence": False,
            "reference_only": True,
            "source_count": 1,
            "source_directions": source_directions,
            "source_values": source_values,
            "price_aligned": aligned,
        }

    # >= 2 sources
    directions = [s["direction"] for s in unique_sources if s["direction"] in {"inflow", "outflow"}]
    has_inflow = "inflow" in directions
    has_outflow = "outflow" in directions

    if has_inflow and has_outflow:
        base_score = Decimal("0.30")
        details = "，".join(f"{s['source']}:{s['value']}亿({s['direction']})" for s in unique_sources)
        reason = f"多源大单/主力口径存在方向分歧（{details}），参考可信度偏低，方向仅作弱参考，请保留分源原值"
        return {
            "credibility": "low",
            "credibility_score": float(base_score),
            "credibility_level": "偏低",
            "credibility_reason": reason,
            "single_source": False,
            "divergence": True,
            "reference_only": True,
            "source_count": source_count,
            "source_directions": source_directions,
            "source_values": source_values,
            "price_aligned": None,
        }
    else:
        base_score = Decimal("0.80")
        common_dir = directions[0] if directions else "neutral"
        dir_label = "流入" if common_dir == "inflow" else ("流出" if common_dir == "outflow" else "平衡")
        reason = f"多源大单/主力统计口径同向{dir_label}，具较高参考价值（非绝对主力身份定性）"
        aligned = None
        if pc_val is not None and pc_val != 0:
            if (common_dir == "inflow" and pc_val > 0) or (common_dir == "outflow" and pc_val < 0):
                base_score += Decimal("0.05")
                reason += "；与当日行情变动同向弱共振"
                aligned = True
            else:
                base_score -= Decimal("0.05")
                reason += "；与当日行情走势背离，需结合量价综合参考"
                aligned = False
        return {
            "credibility": "high",
            "credibility_score": float(base_score),
            "credibility_level": "偏高",
            "credibility_reason": reason,
            "single_source": False,
            "divergence": False,
            "reference_only": True,
            "source_count": source_count,
            "source_directions": source_directions,
            "source_values": source_values,
            "price_aligned": aligned,
        }


def select_fund_flow_source(
    records: Iterable[Mapping[str, Any]],
    *,
    symbol: str | None = None,
    requested_as_of: str | None = None,
    field: str | None = None,
    price_change: Decimal | float | str | None = None,
) -> dict[str, Any]:
    """Select the first valid source instead of requiring multi-source consensus.

    Validation remains strict for date, period/window, field semantics, units,
    finite values, and symbol identity. New-algorithm sources are ranked
    deterministically; lower-ranked valid sources are retained as side evidence.
    Sina Web may provide its own direction only after every new source fails and
    is always marked as a legacy reference.
    """
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for record in records or ():
        candidate, reason = _selection_candidate(
            record,
            field=field,
            symbol=symbol,
            requested_as_of=requested_as_of,
        )
        if candidate is None:
            source = str(record.get("source") or "unknown_source") if isinstance(record, Mapping) else "unknown_source"
            rejected.append({"source": source, "reason": reason or "invalid_record"})
        else:
            accepted.append(candidate)

    if not symbol and len({candidate["symbol"] for candidate in accepted}) > 1:
        rejected.extend(
            {"source": candidate["source"], "reason": "mixed_symbol_identity"}
            for candidate in accepted
        )
        accepted = []

    grouped: dict[tuple[str, str, str, str, str], list[dict[str, Any]]] = {}
    for candidate in accepted:
        grouped.setdefault(
            (
                candidate["source"],
                candidate["field"],
                candidate["period_kind"],
                candidate["time_window"],
                candidate["algorithm_group"],
            ),
            [],
        ).append(candidate)
    valid_groups: list[dict[str, Any]] = []
    for key, candidates in grouped.items():
        group = candidates[0]["algorithm_group"]
        rank = _source_priority(candidates[0]["source"], group)
        summary, reason = _selection_group_summary(candidates, rank=rank)
        if summary is None:
            rejected.append({"source": key[0], "field": key[1], "reason": reason or "invalid_source_group"})
        else:
            valid_groups.append(summary)

    field_rank = {name: index for index, name in enumerate(_FIELD_ORDER)}
    valid_groups.sort(
        key=lambda item: (
            item["fallback_rank"],
            -int(item["as_of"].replace("-", "")),
            field_rank.get(item["field"], len(field_rank)),
            item["source"],
        )
    )
    selected = valid_groups[0] if valid_groups else None
    legacy_groups = [item for item in valid_groups if item["legacy_web_algorithm"]]
    new_groups = [item for item in valid_groups if not item["legacy_web_algorithm"]]
    if selected is not None and new_groups:
        # A legacy group must never outrank a valid new source even if a future
        # provider accidentally reports a lower numeric rank.
        selected = new_groups[0]
    if selected is None and legacy_groups:
        selected = legacy_groups[0]

    raw_values = [
        {
            "source": item["source"],
            "source_family": item["source_family"],
            "algorithm_group": item["algorithm_group"],
            "field": item["field"],
            "value": item["value"],
            "direction": item["direction"],
            "date": item["as_of"],
            "period_kind": item["period_kind"],
            "time_window": item["time_window"],
        }
        for item in valid_groups
    ]
    if selected is None:
        result: dict[str, Any] = {
            "status": "blocked",
            "selection_status": "blocked",
            "data_conflict": False,
            "reason_code": "all_sources_unavailable",
            "selection_reason": "all_sources_unavailable",
            "reason": "所有新算法来源均失败、日期不匹配或字段/单位不可用",
            "requested_as_of": _normalise_date_text(requested_as_of) if requested_as_of else None,
            "algorithm_group": NEW_ALGORITHM_GROUP,
            "selected_source": None,
            "selected_source_family": None,
            "selected_algorithm_group": None,
            "selected_field": field,
            "selected_value": None,
            "selected_unit": "亿元",
            "selected_direction": "blocked",
            "fallback_rank": None,
            "legacy_reference": False,
            "legacy_web_algorithm": False,
            "direction": "blocked",
            "direction_allowed": False,
            "raw_values": raw_values,
            "alternative_sources": [],
            "rejected_sources": rejected,
            "hard_guard": {
                "blocked": True,
                "direction_allowed": False,
                "reason": "all_sources_unavailable",
            },
            "credibility": "none",
            "credibility_score": 0.0,
            "credibility_level": "无",
            "credibility_reason": "所有来源均不可用",
            "single_source": True,
            "divergence": False,
            "reference_only": True,
            "large_order_credibility": {},
        }
        return result

    is_legacy = bool(selected["legacy_web_algorithm"])
    new_fields = {item["field"] for item in new_groups}
    has_r0_net = "r0_net" in new_fields
    if has_r0_net and selected.get("field") == "r0_net":
        # Having r0_net means netamount acts as total funds side evidence (旁证)
        # It must not trigger incomparable_field_semantics to block r0_net direction
        non_side_fields = {f for f in new_fields if f != "netamount"}
        incomparable_fields = len(non_side_fields) >= 2
    else:
        incomparable_fields = len(new_fields) >= 2
    alternatives = [
        item
        for item in valid_groups
        if (
            item["source"],
            item["field"],
            item["period_kind"],
            item["time_window"],
        ) != (
            selected["source"],
            selected["field"],
            selected["period_kind"],
            selected["time_window"],
        )
    ]
    if incomparable_fields:
        selection_reason = "incomparable_field_semantics"
        reason = "新算法组存在多个不同字段同时有效，字段语义不可比，禁止放行方向"
        direction_allowed = False
        hard_guard_blocked = True
        status = "data_conflict"
        direction = "blocked"
        direction_summary = "不可比字段同时有效，方向结论已阻断"
    elif is_legacy:
        selection_reason = "no_new_algorithm_source_legacy_fallback"
        reason = "所有新算法来源不可用后使用新浪 legacy Web 参考值；仅展示该来源自身方向"
        direction_allowed = True
        hard_guard_blocked = False
        status = "selected"
        direction = selected["direction"]
        if selected["field"] == "netamount":
            label = "总资金（非主力口径）"
        else:
            label = "主力资金"
        if selected["direction"] == "outflow":
            direction_summary = f"{label}偏流出"
        elif selected["direction"] == "inflow":
            direction_summary = f"{label}偏流入"
        else:
            direction_summary = f"{label}接近平衡"
    else:
        selection_reason = "new_algorithm_source_priority"
        reason = "按固定来源优先级选择首个日期、字段、单位和数值均有效的来源"
        direction_allowed = True
        hard_guard_blocked = False
        status = "selected"
        direction = selected["direction"]
        if selected["field"] == "netamount":
            label = "总资金（非主力口径）"
        else:
            label = "主力资金"
        if selected["direction"] == "outflow":
            direction_summary = f"{label}偏流出"
        elif selected["direction"] == "inflow":
            direction_summary = f"{label}偏流入"
        else:
            direction_summary = f"{label}接近平衡"

    r0_candidates = [item for item in valid_groups if item.get("field") == "r0_net"]
    # Large-order (lg_net) records corroborate direction credibility but
    # never enter the r0_net value comparison or the selection groups.
    lg_corroboration = [
        item
        for item in (records or [])
        if isinstance(item, Mapping)
        and (item.get("lg_net") is not None or item.get("field") == "lg_net")
        and item.get("status") == "available"
    ]
    cred_info = score_large_order_reference_credibility(
        [*r0_candidates, *lg_corroboration],
        price_change=price_change,
    )

    result = {
        "status": status,
        "selection_status": status,
        "data_conflict": incomparable_fields,
        "reason_code": selection_reason,
        "selection_reason": selection_reason,
        "reason": reason,
        "requested_as_of": _normalise_date_text(requested_as_of) if requested_as_of else None,
        "algorithm_group": selected["algorithm_group"],
        "selected_source": selected["source"],
        "selected_source_family": selected["source_family"],
        "selected_algorithm_group": selected["algorithm_group"],
        "selected_field": selected["field"],
        "selected_value": selected["value"],
        "selected_unit": "亿元",
        "selected_direction": selected["direction"],
        "selected_as_of": selected["as_of"],
        "selected_period_kind": selected["period_kind"],
        "selected_time_window": selected["time_window"],
        "selected_window_days": selected["window_days"],
        "fallback_rank": selected["fallback_rank"],
        "legacy_reference": is_legacy,
        "legacy_web_algorithm": is_legacy,
        "direction": direction,
        "direction_allowed": direction_allowed,
        "field": selected["field"],
        "value": selected["value"],
        "source": selected["source"],
        "source_family": selected["source_family"],
        "as_of": selected["as_of"],
        "records": selected["records"],
        "raw_values": raw_values,
        "alternative_sources": alternatives,
        "legacy_sources": [item for item in valid_groups if item["legacy_web_algorithm"]],
        "new_algorithm_sources": [item for item in valid_groups if not item["legacy_web_algorithm"]],
        "rejected_sources": rejected,
        "hard_guard": {
            "blocked": hard_guard_blocked,
            "direction_allowed": direction_allowed,
            "reason": selection_reason,
        },
        "direction_summary": direction_summary,
        "credibility": cred_info["credibility"],
        "credibility_score": cred_info["credibility_score"],
        "credibility_level": cred_info["credibility_level"],
        "credibility_reason": cred_info["credibility_reason"],
        "single_source": cred_info["single_source"],
        "divergence": cred_info["divergence"],
        "reference_only": True,
        "large_order_credibility": cred_info,
    }
    if is_legacy:
        result["legacy_warning"] = "legacy_web_algorithm：新浪旧 Web，仅供参考，不得冒充新算法来源"
    return result


# Public aliases make the migration discoverable to provider and graph callers.
build_source_selection = select_fund_flow_source
select_source_by_priority = select_fund_flow_source


def _aggregate_daily_field_results(
    field: str,
    grouped: list[tuple[tuple[Any, ...], list[dict[str, Any]]]],
    *,
    relative_dispersion_threshold: Decimal,
    max_days: int = DEFAULT_WINDOW_DAYS,
) -> dict[str, Any]:
    """Consensus each date first, then aggregate the latest daily values."""
    by_date: dict[str, list[tuple[tuple[Any, ...], list[dict[str, Any]]]]] = {}
    for key, observations in grouped:
        by_date.setdefault(str(key[1]), []).append((key, observations))
    dates = sorted(by_date)[-max_days:]
    daily_results: dict[str, Any] = {}
    all_raw_values: list[dict[str, Any]] = []
    for date in dates:
        date_groups = by_date[date]
        if len(date_groups) != 1:
            daily_results[date] = {
                "status": "data_conflict",
                "data_conflict": True,
                "reason_code": "incomparable_alignment",
                "reason": "同一日期存在不同时间窗口、单位或字段记录，无法形成日共识",
                "direction": "blocked",
                "direction_allowed": False,
                "raw_values": [
                    {
                        "source": item["source"],
                        "value": item["value_text"],
                        "date": item["date"],
                        "period_kind": item["period_kind"],
                        "time_window": item["time_window"],
                        "field": item["field"],
                    }
                    for _, source_group in date_groups for item in source_group
                ],
            }
        else:
            daily_results[date] = _evaluate_observation_group(
                date_groups[0][1],
                relative_dispersion_threshold=relative_dispersion_threshold,
            )
        all_raw_values.extend(daily_results[date].get("raw_values", []))

    if not daily_results:
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "no_daily_observation",
            "reason": "没有可用于日共识的记录",
            "direction": "blocked",
            "direction_allowed": False,
            "daily_consensus": {},
        }
    blocked_dates = [date for date, result in daily_results.items() if result.get("status") != "consensus"]
    if blocked_dates:
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "daily_consensus_conflict",
            "semantic_incomparable": any(
                result.get("semantic_incomparable")
                for result in daily_results.values()
            ),
            "reason": "至少一个交易日的新算法组无法形成可解释共识",
            "dates": dates,
            "blocked_dates": blocked_dates,
            "daily_consensus": daily_results,
            "raw_values": all_raw_values,
            "direction": "blocked",
            "direction_allowed": False,
        }

    daily_values = [
        decimal_value(result.get("consensus_value"))
        for result in daily_results.values()
    ]
    if any(value is None for value in daily_values):
        return {
            "status": "data_conflict",
            "data_conflict": True,
            "reason_code": "daily_value_missing",
            "reason": "日共识缺少可聚合的数值",
            "dates": dates,
            "daily_consensus": daily_results,
            "raw_values": all_raw_values,
            "direction": "blocked",
            "direction_allowed": False,
        }
    aggregate = sum((value for value in daily_values if value is not None), Decimal("0"))
    daily_mads = [
        decimal_value(result.get("mad")) or Decimal("0")
        for result in daily_results.values()
    ]
    aggregate_mad = _median(daily_mads) if daily_mads else Decimal("0")
    relative = aggregate_mad if abs(aggregate) <= _EPSILON else aggregate_mad / abs(aggregate)
    direction = _direction_for_field(field, aggregate)
    return {
        "status": "consensus",
        "data_conflict": False,
        "reason_code": "daily_consensus_then_window_aggregate",
        "reason": "新算法组按交易日分别共识后聚合最新交易日窗口",
        "dates": dates,
        "window_days": len(dates),
        "period_kind": "five_day_aggregate" if len(dates) > 1 else "daily_consensus",
        "daily_consensus": daily_results,
        "raw_values": all_raw_values,
        "consensus_value": _decimal_text(aggregate),
        "aggregate_value": _decimal_text(aggregate),
        "median": _decimal_text(aggregate),
        "mad": _decimal_text(aggregate_mad),
        "relative_dispersion": _decimal_text(relative),
        "relative_dispersion_threshold": _decimal_text(relative_dispersion_threshold),
        "direction": direction,
        "direction_allowed": True,
        "contributing_sources": sorted({
            source
            for result in daily_results.values()
            for source in result.get("contributing_sources", [])
        }),
        "outliers": [
            item
            for result in daily_results.values()
            for item in result.get("outliers", [])
        ],
    }


def build_consensus_evidence(
    records: Iterable[Mapping[str, Any]],
    *,
    symbol: str | None = None,
    requested_as_of: str | None = None,
    field: str | None = None,
    relative_dispersion_threshold: Decimal = DEFAULT_RELATIVE_DISPERSION,
) -> dict[str, Any]:
    """Build the legacy median/MAD comparison as audit evidence only.

    ``select_fund_flow_source`` is the direction gate. This function remains
    available for historical diagnostics: legacy Sina Web observations never
    enter the median, MAD, outlier detection, or direction decision here, and
    a ``data_conflict`` result must not be used for buy/sell/accumulation text.
    """
    observations: list[dict[str, Any]] = []
    for record in records:
        if isinstance(record, Mapping):
            observations.extend(_record_observations(record))
    if symbol:
        observations = [item for item in observations if item["symbol"] in {None, symbol}]
    if requested_as_of:
        # requested_as_of is a filter only when a measurement date is present;
        # missing dates remain conflicts rather than being silently backfilled.
        requested_date = _normalise_date_text(requested_as_of)
        observations = [
            item for item in observations
            if item["date"] is None
            or (requested_date is not None and str(item["date"]) <= requested_date)
        ]

    new_observations = [
        item
        for item in observations
        if item["algorithm_group"] == NEW_ALGORITHM_GROUP
        and item["record"].get("automated_consensus_eligible", True)
        and item["record"].get("status") == "available"
    ]
    legacy_observations = [
        item for item in observations if item["algorithm_group"] == LEGACY_WEB_ALGORITHM
    ]
    unknown_observations = [
        item for item in observations if item["algorithm_group"] == UNKNOWN_ALGORITHM_GROUP
    ]
    raw_all = [
        {
            "source": item["source"],
            "algorithm_group": item["algorithm_group"],
            "field": item["field"],
            "value": item["value_text"],
            "raw_value": item["raw_value"],
            "raw_unit": item["raw_unit"],
            "unit": item["unit"],
            "date": item["date"],
            "period_kind": item["period_kind"],
            "time_window": item["time_window"],
        }
        for item in observations
    ]
    base: dict[str, Any] = {
        "algorithm_group": NEW_ALGORITHM_GROUP,
        "group_priority": "new_algorithm_over_legacy_web",
        "status": "data_conflict",
        "data_conflict": True,
        "direction": "blocked",
        "direction_allowed": False,
        "raw_values": raw_all,
        "legacy_sources": [item for item in raw_all if item["algorithm_group"] == LEGACY_WEB_ALGORITHM],
        "unknown_sources": [item for item in raw_all if item["algorithm_group"] == UNKNOWN_ALGORITHM_GROUP],
        "relative_dispersion_threshold": _decimal_text(relative_dispersion_threshold),
        "field_results": {},
    }
    if not new_observations:
        base.update({
            "reason_code": "no_new_algorithm_source",
            "reason": "没有可用于主结论的新算法组来源；legacy Web 仅作旁证",
        })
        return base

    missing_alignment = [
        item for item in new_observations
        if not item["symbol"] or not item["date"] or not item["period_kind"]
        or not item["time_window"] or not item["field"]
    ]
    if missing_alignment:
        base.update({
            "reason_code": "missing_alignment_key",
            "reason": "新算法组来源缺少股票、日期、时间窗口或字段分类，禁止跨源比较",
            "raw_values": raw_all,
        })
        return base

    # Compare each field only against the same field. Date, timestamp/window,
    # unit, and field category are part of the key, so cross-window fill is impossible.
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for item in new_observations:
        if field and item["field"] != field:
            continue
        key = (
            item["symbol"],
            item["date"],
            item["measurement_time"],
            item["period_kind"],
            item["time_window"],
            item["field"],
            item["field_category"],
            item["unit"],
        )
        groups.setdefault(key, []).append(item)

    if not groups:
        base.update({
            "reason_code": "incomparable_fields",
            "reason": "新算法组来源的字段不可比，未进行跨字段平均或回填",
        })
        return base

    source_keys = {
        (item["source"], item["field"], item["date"], item["period_kind"], item["time_window"], item["unit"])
        for item in new_observations
    }
    # Different official fields (for example ``netamount`` vs ``r0_net``) are
    # retained in separate field results and are never averaged together.
    grouped_by_field: dict[str, list[tuple[tuple[Any, ...], list[dict[str, Any]]]]] = {}
    for key, group in groups.items():
        grouped_by_field.setdefault(str(key[5]), []).append((key, group))
    # Prefer the main-force net field for a direction conclusion, then retain
    # all other field results for auditability.
    preferred_fields = [field] if field else list(_FIELD_ORDER)
    preferred_fields = [name for name in preferred_fields if name]
    selected_field = next(
        (name for name in preferred_fields if name in grouped_by_field),
        next(iter(grouped_by_field)),
    )
    field_results: dict[str, Any] = {}
    for field_name, field_groups in grouped_by_field.items():
        field_results[field_name] = _aggregate_daily_field_results(
            field_name,
            field_groups,
            relative_dispersion_threshold=relative_dispersion_threshold,
            max_days=DEFAULT_WINDOW_DAYS,
        )
    selected = field_results[selected_field]
    base.update(selected)
    base["field"] = selected_field
    base["field_category"] = _FIELD_CATEGORIES.get(selected_field, "main_force_component")
    base["field_results"] = field_results
    base["new_algorithm_sources"] = [
        item for item in raw_all if item["algorithm_group"] == NEW_ALGORITHM_GROUP
    ]
    base["legacy_web_is_corroboration_only"] = bool(legacy_observations)
    if base.get("status") == "consensus" and selected_field not in _MAIN_FORCE_FIELDS:
        # A total-net or order-component consensus is valid evidence but cannot
        # be labelled as a main-force buy/sell/accumulation direction.
        base["direction"] = "blocked"
        base["direction_allowed"] = False
        base["reason_code"] = "non_main_force_direction"
        base["reason"] = "仅形成非主力 r0 净额共识，不能替代主力口径方向"
    base["hard_guard"] = {
        "blocked": not bool(base.get("direction_allowed")) or base.get("status") != "consensus",
        "direction_allowed": bool(base.get("direction_allowed")) and base.get("status") == "consensus",
        "reason": base.get("reason") or "consensus available",
    }
    if base.get("direction") == "outflow":
        base["direction_summary"] = "主力偏减持/大额资金偏流出"
    elif base.get("direction") == "inflow":
        base["direction_summary"] = "主力偏增持/大额资金偏流入"
    elif base.get("direction") == "neutral":
        base["direction_summary"] = "主力资金接近平衡"
    else:
        base["direction_summary"] = "方向结论已阻断"
    return base


# Public aliases retain the historical audit API; direction callers use the
# explicit ``select_fund_flow_source`` contract above.
same_field_consensus_audit = build_consensus_evidence
build_same_field_consensus_audit = build_consensus_evidence
consensus_audit = build_consensus_evidence
summarize_source_consensus = build_consensus_evidence
build_consensus = build_consensus_evidence


def consensus_prompt_instruction(consensus: Mapping[str, Any] | None) -> str:
    """Render source-selection and legacy-label instructions for the analyst."""
    if not isinstance(consensus, Mapping):
        return (
            "未提供资金流来源选择 evidence；不得把任一旧 Web 值冒充新算法主力方向，"
            "也不得跨日期、窗口、单位或字段语义回填。"
        )
    if consensus.get("status") in {"selected", "consensus"} and consensus.get("direction_allowed"):
        source = consensus.get("selected_source") or consensus.get("source") or "已选来源"
        field = consensus.get("selected_field") or consensus.get("field") or "未知字段"
        value = consensus.get("selected_value")
        if value is None:
            value = consensus.get("value")
        credibility_level = consensus.get("credibility_level") or (
            "偏高" if consensus.get("credibility") == "high"
            else ("偏低" if consensus.get("credibility") == "low" else "中等偏低")
        )
        credibility_reason = consensus.get("credibility_reason") or ""
        cred_text = f"【参考可信度：{credibility_level}】{credibility_reason}；" if credibility_reason else f"【参考可信度：{credibility_level}】；"
        if consensus.get("legacy_reference") or consensus.get("legacy_web_algorithm"):
            return (
                f"仅有新浪 legacy_web_algorithm 可用，已选择 {source}/{field}={value}；"
                "可以展示该来源自身方向，但必须醒目标注 legacy/旧算法/仅供参考，"
                "不得称为 Eastmoney/THS 新算法，也不得与新算法平均。"
                "平台资金流仅具统计口径参考价值，非主力真实身份或资金流向最终结论。"
            )
        return (
            f"已按固定优先级选择 {source}/{field}={value}，方向来自该来源自身；"
            f"{cred_text}"
            "单一有效新算法来源即可允许方向；其他来源仅作旁证/差异说明，不得跨字段、日期、窗口或单位平均。"
            "【强制约束】平台「主力资金/大单」仅为统计口径代理参考，具有参考价值，"
            "严禁断言为账户级主力身份真相或资金流向最终确定结论；"
            "若同花顺大单与东财主力同向，参考可信度偏高；若存在分歧，必须如实陈述分歧并将方向仅作弱参考。"
        )
    return (
        "资金流来源选择不可用（全部来源失败、日期/字段/单位/窗口不合格）；"
        "必须保留各源原值，禁止输出增持、减持、吸筹等方向摘要。"
    )


# DAV-2484: 仅 netamount 可用时，正文不得把统计口径写成主力吸筹/建仓/增减持。
# 词表与否定规则写死（不做语义猜测）：否定词必须出现在禁词之前、且在同一个
# 分句内才放行；禁词之后的否定词不算；单字「非」不算否定（「非常明显」）。
_MAIN_FORCE_FORBIDDEN_TERMS = (
    "主力吸筹", "主力建仓", "主力增持", "主力减持", "主力派发",
    "主力悄然吸筹", "主力大幅增持", "主力大幅减持",
    "主力资金吸筹", "主力资金建仓", "主力资金增持", "主力资金减持", "主力资金派发",
)

_NEGATION_TOKENS = (
    "严禁", "禁止", "不得", "不应", "不能", "不构成", "并非", "不宜", "切勿",
    "不输出", "不出现", "不予采纳", "不具备", "无法生成", "无法", "明确排除",
)

# Only match explicit "无…证据支持" support-negation structures (e.g.
# "无证据支持", "无资金分层证据支持", "无充分/有效/有力证据支持") using a
# closed modifier whitelist so affirmative "无X" phrases (e.g. "无数",
# "无可辩驳", "无懈可击") and cross-phrase assertions ("无抛压多项证据支持")
# never slip past the guard. Never add bare "无", so "无疑是…", "无视…", and
# "有无证据支持…" stay blocked.
_NO_EVIDENCE_MODIFIER_ATOM = (
    r"资金分层|资金流向|资金流|资金|分层|分单|分档|"
    r"超大单|特大单|大单|中单|小单|订单|主力资金|主力|机构|席位|龙虎榜|"
    r"账户级|账户|微观|结构化|口径|数据|指标|维度|来源|盘口|"
    r"任何|充分|足够|有效|有力|直接|明确|确凿|可靠|实质性|实质|"
    r"客观|量化|统计|独立|多日|历史|当日|相应|相关|额外|更多|"
    r"的|/"
)
_NEGATION_PATTERNS = (
    re.compile(
        rf"(?<![不非没有])无(?:(?:{_NO_EVIDENCE_MODIFIER_ATOM}){{0,8}})证据支持"
    ),
)

_CONTRAST_AFTER_NEGATION_PATTERN = re.compile(r"但|然而|却|反而|而是|不过|实则")

_CLAUSE_DELIMITER = re.compile(r"[，。；！？\n]")


def _prefix_has_negation(prefix: str) -> bool:
    """Return True when a same-clause prefix before a term clearly negates it."""
    if any(token in prefix for token in _NEGATION_TOKENS):
        return True
    for pattern in _NEGATION_PATTERNS:
        for match in pattern.finditer(prefix):
            if not _CONTRAST_AFTER_NEGATION_PATTERN.search(prefix[match.end():]):
                return True
    return False


def find_non_main_force_violations(text: str | None) -> list[str]:
    """返回未被否定的主力吸筹/建仓/增减持措辞（按固定词表顺序，去重）。

    判定规则（DAV-2484 §二.1，写死、不做语义猜测）：

    * 分句按 ``，。；！？`` 与换行切分；
    * 只有否定词或明确否定支撑结构（如 ``无…证据支持``，不含裸词 ``无``）
      出现在禁词**之前**、且两者在**同一分句**内，该次命中才放行；
    * 禁词之后才出现的否定词不算（``主力建仓，并非洗盘`` 仍拦截）；
    * 单字「非」不在否定词表内（``主力建仓非常明显`` 仍拦截）。

    同一分句里同一禁词既有被否定的出现、又有未被否定的出现时，仍按违规
    返回——只要有一处是断言就必须拦截。
    """
    if not isinstance(text, str) or not text:
        return []
    text = re.sub(r"[*_~`]", "", text)
    violations: list[str] = []
    for clause in _CLAUSE_DELIMITER.split(text):
        for term in _MAIN_FORCE_FORBIDDEN_TERMS:
            if term in violations:
                continue
            index = clause.find(term)
            while index != -1:
                if not _prefix_has_negation(clause[:index]):
                    violations.append(term)
                    break
                index = clause.find(term, index + len(term))
    return violations


# DAV-2386 #2: 任一「亿元」金额。仅当所在行/标签被判定为「个股自身当日主力净额」
# 作用域时才作为 r0_net 提取——用于汇总表行、带日期的 5 日序列行与 `r0_net`
# 小标题行，避免把个股自己的数字整份弃权（not_checked）。
_MODEL_ANY_YI_AMOUNT = re.compile(
    r"([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s*亿"
)

_FIELD_VALUE_PATTERNS = {
    "r0_net": (
        re.compile(
            r"主力(?:资金)?(?:[^\n。；;，,0-9]{0,6}?)?(?:净)?(?:流入额?|流出额?|流入|流出|额|资金净额)[^\n。；;，,]{0,20}?(?:为|达|为约|约|：|:)?\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*亿"
        ),
    ),
    "netamount": (
        re.compile(
            r"(?<!主力)(?:总资金|全市场总资金|全市场资金|全市场|总)?(?:[^\n。；;，,0-9]{0,6}?)?(?:净)?(?:流入额?|流出额?|流入|流出|净额)[^\n。；;，,]{0,20}?(?:为|达|为约|约|：|:)?\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(亿(?:元)?|万元?)"
        ),
    ),
}

# DAV-2484: netamount 只接受明确的净额语义。总流入/总流出是毛流（gross
# flow），与净额（net）不是同一字段；把「总流入资金 17.55 亿元，总流出
# 资金 17.58 亿元，总资金净额为 -0.03519 亿元」中的毛流当净额，会把数值
# 全部正确的报告误判为写错。
_NETAMOUNT_NET_LABELS = ("净额", "净流入", "净流出")


def _model_netamount_has_net_semantics(
    text: str, number_start: int, number_end: int,
) -> bool:
    """该 netamount 候选值的标签是否明确声明了「净额/净流入/净流出」。

    只认同一分句内紧邻数值之前（即真正绑定该数值）的标签：

    * ``总资金净额 17.55 亿`` / ``净额 17.55 亿`` / ``主力净流入 17.55 亿``
      有净额语义，可作 netamount；
    * ``总流入资金 17.55 亿元`` / ``总流出 17.55 亿元`` / ``17.55 亿元的总流入``
      只有毛流语义，不得当 netamount 抽取。

    分句按 ``，。；;\\n`` 切分（复用 ``_model_clause_bounds``），因此同一句里
    「总流入 …，总资金净额 …」的两笔读数各自按自己的标签判定，互不借用。
    数值后面的标签不参与判定：宁可少抽一条毛流，也不让它冒充净额。
    """
    clause_start, _clause_end = _model_clause_bounds(text, number_start, number_end)
    prefix = _model_mask_parentheticals(text[clause_start:number_start])
    prefix = re.sub(r"[*`\s]", "", prefix)
    net_spans = [
        (match.start(), match.end())
        for label in _NETAMOUNT_NET_LABELS
        for match in re.finditer(label, prefix)
    ]
    # 「流入/流出」前面紧贴「净」时是净额短语（净流入/净流出/净流入资金），
    # 不再算毛流；否则就是总流入/总流出/流入资金/流出资金一类的毛流标签。
    gross_spans = [
        (match.start(), match.end())
        for label in ("流入", "流出")
        for match in re.finditer(label, prefix)
        if match.start() == 0 or prefix[match.start() - 1] != "净"
    ]
    labels = net_spans + gross_spans
    if not labels:
        return False
    # 离数值最近（结束位置最靠后）的标签决定口径；「净额 -351.90 万元
    # （流入 17.55 亿」里的 17.55 属于括号内的毛流分量，不得冒领前面的净额。
    nearest = max(labels, key=lambda span: (span[1], span[0]))
    return nearest in net_spans


def _model_amount_value(match: re.Match[str]) -> Decimal | None:
    """Convert a matched model amount to canonical 亿元."""
    value = decimal_value(match.group(1))
    if value is None:
        return None
    unit = match.group(2) if match.lastindex and match.lastindex >= 2 else "亿"
    if unit.startswith("万"):
        value /= Decimal("10000")
    return value


# ---------------------------------------------------------------------------
# DAV-1291 F1/F2: date binding and generalized interval attribution for model
# value mentions. A mention is classified as ``daily`` (compare against the
# requested as-of day), ``dated`` (compare against the same calendar date in
# structured records), ``interval`` (compare against the same N-day cumulative
# window), ``cumulative`` (legacy 累计/合计/总计 wording without an explicit N,
# compared against the caller's window), or ``interval_unverifiable`` (symbolic
# ranges such as 近一月/本周/以来 that have no exact structured window).
# ---------------------------------------------------------------------------

_CN_DIGIT = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _cn_int(text: str | None) -> int | None:
    """Parse Arabic digits or simple Chinese numerals (一..九十九/百)."""
    if not text:
        return None
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if "百" in text:
        left, _, right = text.partition("百")
        hundreds = _CN_DIGIT.get(left, 1) if left else 1
        if left and left not in _CN_DIGIT:
            return None
        rest = _cn_int(right) if right else 0
        if rest is None:
            return None
        return hundreds * 100 + rest
    if "十" in text:
        left, _, right = text.partition("十")
        if left and left not in _CN_DIGIT:
            return None
        if right and right not in _CN_DIGIT:
            return None
        tens = _CN_DIGIT.get(left, 1) if left else 1
        units = _CN_DIGIT.get(right, 0) if right else 0
        return tens * 10 + units
    if len(text) == 1 and text in _CN_DIGIT:
        return _CN_DIGIT[text]
    return None


# Explicit calendar dates inside model prose.
_MODEL_DATE_YMD = re.compile(
    r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*日?"
)
_MODEL_DATE_MD_CN = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_MODEL_DATE_MD_NUM = re.compile(r"(?<![\d\-/.])(\d{1,2})\s*[-/]\s*(\d{1,2})(?![\d\-/亿])")

# A date immediately following a comparison preposition is a reference point,
# not the reading's date. Other dates remain eligible even when the surrounding
# sentence describes a historical high, low, or change in volume.
_MODEL_COMPARISON_DATE_PREFIX = re.compile(r"(?:较|相较于?|相比)\s*$")
_MODEL_COMPARISON_NOTE = re.compile(r"较|相较|相比|高点|低点|萎缩|此前|前一日|同比|环比")

# Interval window markers; numeric forms generalize ``N日 / 近N日 / N个交易日``.
_INTERVAL_NUM = r"(?:\d+|十|[一二三四五六七八九两]十[一二三四五六七八九]?|[一二三四五六七八九两]?十|[一二三四五六七八九两])"
_MODEL_INTERVAL_TRADE_DAYS = re.compile(
    rf"(?:近|最近|过去)?\s*(?<![前上下第])({_INTERVAL_NUM})\s*个?交易日"
)
_MODEL_INTERVAL_NEAR_DAYS = re.compile(
    rf"(?:近|最近|过去)\s*({_INTERVAL_NUM})\s*日"
)
_MODEL_INTERVAL_BARE_DAYS = re.compile(
    rf"(?<![前上下第昨当])({_INTERVAL_NUM})\s*日(?!内|均|期|历|前|后)"
)
_MODEL_INTERVAL_SYMBOLIC = re.compile(
    rf"本周|上周|当周|周内|本周以来|本个?月|上月|当月|月内|本季度?|上季度?|"
    rf"年以来|月以来|以来|区间|期间|时段|周期|"
    rf"近\s*(?:{_INTERVAL_NUM}\s*个?)?\s*(?:周|星期|月|季度?|年)"
)
_MODEL_CUMULATIVE = re.compile(r"累计|合计|总计|累加|共计")
_MODEL_DAILY_MARKER = re.compile(r"今日|当日|单日|本日|日内")
_MODEL_YI_NUMBER = re.compile(r"\d+(?:\.\d*)?\s*亿")
# Values whose clause explicitly scopes them to the sector/market rather than
# the analysed symbol (e.g. ``9月10日银行板块整体主力资金净流入2.10亿元``)
# must not be compared against the symbol's own structured records.
_OUT_OF_SCOPE_MARKERS = ("板块", "行业", "全市场", "两市")

# DAV-1428: these are attribution rules, not changes to the guard's tolerance.
_MODEL_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_MODEL_AMOUNT_RANGE = re.compile(
    rf"{_MODEL_NUMBER}\s*(?:亿元?)?\s*[~～至到–-]\s*{_MODEL_NUMBER}\s*亿"
)
_MODEL_DATE_RANGE = re.compile(
    r"(\d{1,2})\s*月\s*(\d{1,2})\s*日\s*[至到–\-~～与和、及]\s*"
    r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日"
)
# 数字月日区间（「11-20 至 11-23」「11-17至11-20」「12-14～12-15」）。与上面的「11月20日至
# 11月23日」同组、同捕获顺序，便于共用同一套窗口解析。
_MODEL_DATE_RANGE_NUM = re.compile(
    r"(?<![\d\-/.])(\d{1,2})\s*[-/]\s*(\d{1,2})\s*日?\s*[至到–~～与和、及]\s*"
    r"(\d{1,2})\s*[-/]\s*(\d{1,2})(?![\d\-/亿])"
)


def _iter_model_date_ranges(segment: str) -> list[re.Match[str]]:
    """All explicit date ranges (month-day and numeric MD forms) in ``segment``."""
    matches = list(_MODEL_DATE_RANGE.finditer(segment)) + list(
        _MODEL_DATE_RANGE_NUM.finditer(segment)
    )
    matches.sort(key=lambda match: (match.start(), -(match.end() - match.start())))
    ranges: list[re.Match[str]] = []
    occupied = -1
    for match in matches:
        if match.start() < occupied:
            continue
        # 「9月15日、9月16日」「11月6日与11月9日」是并列日期清单，不是
        # 连续区间；两端都写了月份时只按清单处理（单日值各自归属）。
        if match.group(3) is not None and re.search(r"[、与和及]", match.group(0)):
            continue
        ranges.append(match)
        occupied = match.end()
    return ranges


def _date_range_scopes_amount(
    segment: str,
    match: re.Match[str],
    amount_start: int,
    *,
    amount_inside_paren: bool = False,
) -> bool:
    """DAV-2478: 已闭合括号里的区间不跨括号作用到后面的金额。

    「前4日（10-22 至 10-27）…，5日累计 … -1.97 亿元」与「连续三个交易日
    （09-30至10-09）累计…（合计约 +0.6089 亿元）」里的区间只属于它所在的
    括号；若金额又落在另一个括号里，不能再把外层区间的窗口套到内层金额上。
    同一括号内的「（11-20 至 11-23 合计 … 11.38 亿元）」不受影响；区间括号
    闭合后直接跟谓语与本句金额（「（10月28日至10月30日）主力净流入累计达
    5.63 亿元」）也不受影响。
    """
    if amount_start <= match.end():
        return False
    if not re.search(r"[)）]", segment[match.end():amount_start]):
        return True
    return not amount_inside_paren


def _clause_has_own_date_token(prefix: str) -> bool:
    """True when the amount's own clause already names a day/window.

    「10 日与 11 日主力净额连续两日转正（合计 … 1.26 亿元）」自带日期，
    不能再回退到前一句的「11 月 6 日与 9 日」区间。
    """
    if _iter_model_dates(prefix):
        return True
    return bool(re.search(r"(?<!\d)\d{1,2}\s*日", prefix))


_MODEL_CONDITION = re.compile(
    r"若|如果|预期|预计|预测|目标|情景|假设|路径|条件|阈值|推演|预警|触发|观察项|"
    r"能否|是否|需(?:达到|突破|维持)|维持在.*以上|[>≥].*亿元?/日"
)
_MODEL_TRIGGER_THRESHOLD = re.compile(
    r"(?:单日|当日)?主力(?:资金)?净额"
    r"(?:绝对值|(?:\s*单日)?\s*(?:转[正负]且)?(?:净)?(?:流出|流入)规模)[*_\x60\s]*"
    r"(?:突破|超过|超出|大于|高于|[>＞])"
)
_MODEL_TRIGGER_CONSEQUENCE = re.compile(
    r"(?:→|=>|进入[^，,。；;\n]{0,20}(?:区间|量级)|"
    r"升级为|构成[^，,。；;\n]{0,20}信号|触发)"
)
_MODEL_TRIGGER_INVALIDATION = re.compile(r"作废|失效")
_MODEL_CURRENT = re.compile(r"今日|当日|实测|当前|截至分析日")
_MODEL_ASOF_MARKER = re.compile(r"今日|当日|本日|当前单日|截至分析日")
_MODEL_SELECTED_READING = re.compile(r"(?:采信|选定|实测)[^，,。；;|]{0,20}r0_net\s*=", re.I)
_MODEL_REFERENCE_SOURCE = re.compile(
    r"阶段[一1](?:宏观|技术|报告|数据|口径|提到|引用|主力|资金|净额|净流[入出])|"
    r"(?:他源|第三方|其他来源|另一(?:来源|口径|数据链)|不同口径|外部(?:报告|来源))"
    r"(?:的|引用|数据|报告|显示|[：:])"
)
_MODEL_OWN_SOURCE = re.compile(
    r"本(?:股|标的|报告|序列|源)|"
    r"(?:东方财富|东财)(?:直连|同日|当日|[\s*\x60_]*(?:r0[\s_\-]*net|主力))",
    re.IGNORECASE,
)
_MODEL_SUBWINDOW = re.compile(
    rf"(?:其余|剩余)\s*{_INTERVAL_NUM}\s*(?:个?交易日|天|日)"
    r"[^，,。；;|]{0,14}(?:累[计积]|合计|总计)"
)
_MODEL_PRIOR_TOTAL = re.compile(
    rf"前\s*({_INTERVAL_NUM})\s*(?:个?交易日|日)\s*"
    r"(?:主力(?:资金)?|资金|净额|的|[（(\s])*(?:累[计积]|合计|总计)"
)
_MODEL_CONDITION_OPERATOR = re.compile(r"(?:[≥≤±]|[><＞＜]=?|至少|至多)\s*[*_\x60\s]*$")
_MODEL_SUPPORT_SCENARIO = re.compile(r"^\s*[-* ]*支撑(?:有效|失效)(?:候选)?[* ]*[：:]")
_MODEL_AUXILIARY_AMOUNT = re.compile(
    r"(?:流通市值|总市值|市值|成交额|成交金额|流通盘|均值|日均|平均(?:值|净额|净流[入出])?)"
    r"(?:(?:大约|高达|不足|超过|介于|[为仅约达有的是近])|[\s：:（(*_\x60]){0,16}"
    r"(?:[+−\-]\s*)?$"
)
_MODEL_AUXILIARY_SUFFIX = re.compile(
    r"^(?:元)?[\s*_\x60]*(?:(?:以上|以下|左右|量级)?的\s*|量级\s*)?"
    r"(?:级\s*)?(?:流通盘|总股本|流通市值|总市值|市值|成交额|成交金额)"
)
_MODEL_MAGNITUDE_SUFFIX = re.compile(r"^(?:元)?[\s*_\x60]*量级")
_MODEL_MAGNITUDE_TRANSITION_END = re.compile(
    r"(?:由|从)[^，,。；;\n]{0,24}量级[*_\x60\s]*[\u4e00-\u9fff]{0,4}?(?:至|到|转(?:为|成)?)\s*[*_\x60\s]*$"
)
_MODEL_RATIO_ESTIMATE = re.compile(
    r"(?:按|依据|根据|由|用|从)[^，,。；;|]{0,30}(?:市值|成交额|比率|占比|比例|[%％])"
    r"[^，,。；;|]{0,18}(?:反推|倒推|推算|折算|估算)"
)
_MODEL_DIRECT_WINDOW = re.compile(
    rf"(?:近|过去|最近)?\s*{_INTERVAL_NUM}\s*(?:个?交易日|日)"
    r"\s*(?:聚合|累[计积]|合计|主力|资金)"
)
_MODEL_OWN_READING = re.compile(r"r0[\s_\-]*net|主力[^，,。；;|]{0,12}?(?:净额|净流[入出])", re.I)
_MODEL_GROSS_SUFFIX = re.compile(r"^(?:元)?[\s*\x60]*的?\s*(?:总|总资金)(?:流入|流出)")
_MODEL_AUXILIARY_READING = re.compile(r"(?:较|相较|相比)[^，,。；;|]{0,22}(?:均值|日均|平均值)")
_MODEL_DENOMINATOR_TAIL = re.compile(
    r"(?:成交额|成交金额|流通市值|总市值|市值)[^。；;，,]{0,40}"
    r"(?:\d+(?:\.\d*)?\s*亿\s*/\s*|/\s*)$"
)
_MODEL_TABLE_SPLIT = re.compile(r"亿(?:元)?[*_\x60\s]*(/)(?=[^/|\n]*\d[\d.]*\s*亿)")

_MODEL_OTHER_SUBJECT = re.compile(r"板块|行业|全市场|两市|概念|可比公司|同行|龙头")
_MODEL_OWN_SUBJECT = re.compile(r"本标的|本股|个股|目标(?:个股|标的)|自身")
# DAV-2585: 「该股/该标的」是指代词而非无条件自指，须按句内最近明确证券
# （explicit_targets）解析归属；仅在句内无前序外部证券或最近明确证券即为
# 目标股时才归属目标股。
_MODEL_ANAPHORIC_SUBJECT = re.compile(r"该股|该标的")
# 申万一级行业（30 个；移除高频普通词“综合”，带“综合板块/综合行业”后缀的由 _MODEL_OTHER_SUBJECT 覆盖）：
# 未带「板块/行业」后缀时，直接充当资金流主语的行业读数（「12/15 医药生物主力资金净流出约 20.24 亿元」）不得误绑为个股。
_MODEL_SHENWAN_L1_MULTI = (
    "医药生物", "食品饮料", "电力设备", "机械设备", "有色金属", "石油石化",
    "基础化工", "家用电器", "非银金融", "公用事业", "交通运输", "国防军工",
    "农林牧渔", "建筑装饰", "商贸零售", "社会服务", "轻工制造", "美容护理",
    "纺织服饰", "建筑材料", "计算机", "房地产",
)
_MODEL_SHENWAN_L1_SHORT = (
    "电子", "煤炭", "汽车", "银行", "通信", "钢铁", "传媒", "环保",
)
_MODEL_SW_INDUSTRY_SUBJECT = re.compile(
    "(?:"
    + "|".join(re.escape(name) for name in _MODEL_SHENWAN_L1_MULTI)
    + "|(?<![\\u4e00-\\u9fff])(?:"
    + "|".join(re.escape(name) for name in _MODEL_SHENWAN_L1_SHORT)
    + ")"
    + r")(?:(?:整体|板块|行业)?(?:主力|大单|超大单|资金|单日|当日|累计)*(?:净)?(?:流入|流出|净额))"
)
# DAV-2585: 市场/交易板块主体（科创板/创业板/北交所/沪市主板/深市主板/主板）
# 仅在直接充当资金流主语时判为外部主体，避免「作为科创板最大权重股，
# 逆势获得 +4.54 亿元」等个股叙述被误剔除。
_MODEL_MARKET_BOARD_SUBJECT = re.compile(
    r"(?:科创板|创业板|北交所|沪市主板|深市主板|主板)"
    r"(?:整体|今日|当日|单日|昨日|主力|大单|超大单|资金|累计|合计)*(?:净)?(?:流入|流出|净额)"
)
# DAV-2585: 同一无逗号分句内，板块主语已闭合于前序金额时，仅当后续片段为
# 同一指标的过渡终点（「扩大至/收窄至/转为…」）才继续由该板块主语持有；
# 其余任何后续主语/连接词（「且公司」「并本公司」「而该股」「同时」等）均
# 终止前序板块对后续金额的占用。「背景下/之下/之际/期间」修饰语亦然。
_MODEL_BOARD_AMOUNT_CONTINUATION = re.compile(
    r"^(?:元)?[*_\x60\s]*"
    r"(?:扩大|收窄|放大|缩小|缩减|回升|回落|上升|下降|降低|增加|增长|减少|增|减|降|升|跌|涨)?"
    r"(?:至|到|转[为成]?|变[为成]?)"
    r"(?:净?(?:流入|流出))?"
    r"[*_\x60\s约达为近]*$"
)
_MODEL_BOARD_BACKGROUND_MODIFIER = re.compile(r"(?:背景|之下|之际|期间)")
_MODEL_LOWER_BOUND = re.compile(r"(?:不低于|突破|超过|超|逾)\s*$")
_MODEL_UPPER_BOUND = re.compile(r"(?:不足|低于|不到)\s*$")
# 「不超过/不高于」以「超过」结尾，必须先于下界判定，否则被误读成下界。
_MODEL_UPPER_BOUND_NEGATED = re.compile(r"(?:不超过|不高于|不超)\s*$")
_MODEL_OTHER_FIELDS = tuple(sorted({
    *(_COMPONENT_ALIASES.keys()),
    *(name for name, field in _FIELD_ALIASES.items()
      if field == "netamount" and name != "净额"),
    "中单", "小单", "总净额", "netamount", "非主力", "同花顺大单",
}, key=len, reverse=True))

# DAV-2373 #1: 金额被并列/命名的其他主体持有时，它不是本标的的读数。
# 「白酒（+31.89亿元）、保险（+23.72亿元）」与「半导体、通信设备、汽车零部件
# 主力净流入分别高达 88.56 亿、76.58 亿」都把金额分配给命名主体，主体不是
# 目标个股；仅靠当前子句是否出现「板块/行业」二字会漏判（见 DAV-2372）。
_MODEL_AMOUNT_OWNER_PAIR = re.compile(
    r"([\u4e00-\u9fffA-Za-z]{2,20})\s*[（(][ \t]*([+-]?\d[^）)\n]{0,14}?亿)"
)
# 口径/指标/泛称片段不是主体名（「主力净流入（+1.2亿元）」不是板块金额）。
_MODEL_OWNER_REJECT = (
    "主力", "大单", "超大单", "中单", "小单", "净额", "净流入", "净流出",
    "流入", "流出", "资金", "合计", "总计", "累计", "个股", "全市场",
    "板块", "行业", "两市", "今日", "当日", "单日", "本日", "区间",
)
_MODEL_SUBJECT_ITEM = re.compile(r"[\u4e00-\u9fffA-Za-z]{1,10}")
# DAV-2373 #3: 「连续4日净流出超1.43亿元后，11月2日转为流入」——后一并列句的
# 日期是该阶段之后的日期，不是这个多日窗口的结束日。
_MODEL_TRANSITION_END = re.compile(r"(?:元)?[）)]*\s*(?:之?后|以后|以来)\s*[*_`\s]*$")
# DAV-2373 #4: 「由 2.26 亿元缩减至 0.59 亿元」——前者是期初值，后者才是当期值。
_MODEL_PREVIOUS_VALUE_PREFIX = re.compile(r"(?:由|从)\s*[*_`\s]*$")
# DAV-2388 #2: 「较前一日的 -2.84 亿元」——前一期读数，对齐上一交易日，不是当日值。
_MODEL_PRIOR_PERIOD_PREFIX = re.compile(
    r"(?:较|相较于|相比|对比|相较)\s*(?:之)?[前上]\s*(?:一|1)?\s*(?:个)?\s*(?:交易)?日\s*的?\s*[*_`\s]*$"
)
# DAV-2585: 「较前日扩大约1.0342亿元」「较前日收窄约0.4514亿元」是环比变动
# 差值，不是当日或前一日的 r0_net 绝对水平；「较前日收窄至/扩大至 X 亿元」
# 仍表示当期水平值，不在此列。
_MODEL_PRIOR_PERIOD_DELTA_PREFIX = re.compile(
    r"(?:较|相较于|相比|对比|相较)\s*(?:之)?[前上昨]\s*(?:一|1)?\s*(?:个)?\s*(?:交易)?日"
    r"(?:[^\n。；;，,|]{0,8}?)?"
    r"(?:扩大|收窄)"
    r"(?:了\s*约|了|约|大约|大概|近|达)?\s*[*_`\s]*$"
)
_MODEL_PREVIOUS_VALUE_SUFFIX = re.compile(
    r"(?:元)?\s*[\u4e00-\u9fff]{0,4}?(?:至|到|转(?:为|成)?)\s*[+\-]?\d"
)

# DAV-2478 规则 3：只有「回升/降至」这类累计值自身的升/降表述，X 才是
# 「同一累计窗口去掉 as-of 当日」；「由 A 缩减至 B」的 A 仍按原有期初值口径，
# 不因本规则改写。
_MODEL_CUMULATIVE_REBOUND = re.compile(
    r"(?:回升|回落|降至|降到|回落到|下降至|下滑至|收窄至)"
)

# DAV-2383 #2: 「由A缩减至B」的终点值 B 也必须成为一条当期 mention，否则把 B
# 写错（9.99 / -9.99）不会产生任何比对，错误数字被静默放行。
_MODEL_TRANSITION_ENDPOINT = re.compile(
    r"(?:元)?\s*[\u4e00-\u9fff]{0,4}?(?:至|到|转(?:为|成)?)\s*"
    r"([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(亿(?:元)?|万元?)"
)
# DAV-2373 #6: 「5日累计主力净额」在金额前自带聚合窗口，句内趋势修饰语不得覆盖。
_MODEL_EXPLICIT_WINDOW = re.compile(
    rf"({_INTERVAL_NUM})\s*个?\s*(?:交易日|日)\s*"
    rf"(?:主力(?:资金)?|大单|超大单|净额|资金)*\s*(?:累计|合计|累加|共计)"
)
# DAV-2373 #2 / DAV-2383 #1: 只有「绝对量 + 上界措辞」才约束 |净额|、不附加方向。
# 原词表（绝对|幅度|规模|绝对值）过宽：把「净流入规模/幅度超过1.2亿元」也当成
# 绝对值口径，整段跳过了同向校验，失败方向被静默放行。
_MODEL_ABSOLUTE_MAGNITUDE = re.compile(
    r"绝对(?:净额|金额|值|净流入|净流出)[^\n。；;，,]{0,6}?"
    r"(?:以内|以下|不超过|不高于|不超)"
)
# DAV-2386 #1/#2: 「个股自身当日主力净额」的标签文字。它既可能是金额前的小标题
# （「主力净额合计（超大单+大单代理口径）：」），也可能是父级列表项
# （「近 5 日主力资金净流向（`r0_net`）」）由序列行继承。
_MODEL_OWN_NET_LABEL = re.compile(
    r"(?:r0[\s_\-]*net|主力(?:资金)?(?:大单)?(?:的)?(?:净额|净流入额?|净流出额?))",
    re.IGNORECASE,
)
_MODEL_MAIN_LARGE_ORDER_NET = re.compile(
    r"主力\s*[/／]\s*大单\s*(?:净额|净流[入出]额?)"
)


def _model_main_large_order_net_owns_amount(prefix: str) -> bool:
    """Keep the slash alias only when it is the local amount owner."""
    clean = re.sub(r"[*`\s]", "", prefix)
    matches = list(_MODEL_MAIN_LARGE_ORDER_NET.finditer(clean))
    if not matches:
        return False
    tail = clean[matches[-1].end():]
    return not re.search(r"[，,；;]|[+-]?\d+(?:\.\d*)?\s*亿|其中", tail)


# 显式 `r0_net` 标记比「大单」等成分词更权威：标了 r0_net 的就是主力净额。
_MODEL_OWN_NET_MARKER = re.compile(r"r0[\s_\-]*net", re.IGNORECASE)
# 「主力净额合计」是分单分量的合计口径（个股当日主力净额），不是多日累计。
_MODEL_OWN_NET_TOTAL = re.compile(
    r"主力(?:资金)?(?:大单)?(?:净额|净流入额?|净流出额?)\s*(?:合计|总计|汇总)"
)
# LaTeX 行内公式：`$-0.5733$`、`$r0\_net$`。保留 $ 会把金额/标签挡在模式外。
_MODEL_INLINE_MATH = re.compile(r"\$([^$\n]{0,80})\$")
# DAV-2386 #2: 「带日期的序列行」（`- 2026-11-02：+3.86 亿元`）。这类行本身没有
# 字段标签，作用域来自父级列表项/小标题；只有这种行才允许继承行级标签，
# 句内散文（「3 日累计净买入额达到 +31.18 亿元」）不得凭同行标签被当成 r0_net。
_MODEL_SEQUENCE_ROW = re.compile(
    r"^[ \t>|]*(?:[-*+][ \t]+)?"
    r"(?:\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}|\d{1,2}\s*[-/月]\s*\d{1,2}\s*日?)"
)
# DAV-2388 #1: 「连续第 3 个交易日净流出态势」是连续天数序数（今日是第 3 天），
# 不是这个金额的 N 日聚合窗口。`_MODEL_INTERVAL_TRADE_DAYS` 的「第」否定断言会被
# 「第」与数字之间的空格绕开，故在匹配前先遮掉这类序数词。
_MODEL_STREAK_ORDINAL = re.compile(rf"第\s*{_INTERVAL_NUM}\s*个?\s*交易日")
# DAV-2412: 「连续 N 个交易日 / 连续 N 日」（不带「第」）同样是连续天数趋势
# 描述。金额与该措辞同处一个从句时（金额本身是这段连续趋势谓语的一部分，
# 如 411c1ab1「连续 4 日主力资金分组大幅净流出超 1.43 亿元」）仍按原口径作为
# 该段的聚合窗口；但 prefix/suffix 里与金额隔着从句边界的连续段措辞
# （aba4b9cf 误拦原文：「+0.16 亿元），终结了此前连续4个交易日的净流出状态」）
# 描述的是此前一段状态，不是本金额的求和窗口，window_days 不得由此推导。
_MODEL_STREAK_PHRASE = re.compile(
    rf"连续\s*{_INTERVAL_NUM}\s*个?\s*(?:交易日|日)"
)
# DAV-2478： 「此前连续 N 个交易日」的窗口截止到 as-of 的前一交易日，不含
# as-of 当日。只有显式的「此前/在此之前/之前」才改写窗口端点；不带时间副词的
# 「连续 N 日」仍按含当日的近 N 日窗口核对。
_MODEL_PRIOR_STREAK = re.compile(
    rf"(?:此前|在此之前|之前)\s*(?:的)?\s*连续\s*{_INTERVAL_NUM}\s*个?\s*(?:交易日|日)"
)
# 「万元」金额：括号里自带另一笔（万元）读数时同样是独立读数。
_MODEL_WAN_NUMBER = re.compile(r"\d+(?:\.\d*)?\s*万")
# DAV-2388 #2: 逐日枚举列表标记（「分别为 -2.22 亿、-1.09 亿」「分别录得 +8.03
# 亿元、+0.43 亿元」），各项共用行首标签，本身没有归属日。
_MODEL_ENUM_MARKER = re.compile(
    r"分别(?:录得|录|为|达|是|流入|流出|增至|下降至)?|依次(?:录得|为)?"
)
# 枚举项分隔符：顿号/逗号，以及「及/以及/与/和」这类并列词。
_MODEL_ENUM_DELIMITER = re.compile(r"[、，,]|以及|及|与|和")

# DAV-2469 P2: 明确标注为「触发/预警/阈值」的情景是条件值，不是实际读数。
# 只认显式词组，避免把「条件」「预警」等在标题/推演段的泛用词当成条件作用域。
_MODEL_EXPLICIT_CONDITION = re.compile(
    r"触发条件|触发阈值|预警条件|预警阈值|观察条件|观察阈值|阈值触发|条件阈值|"
    r"(?:做多|做空|买入|卖出|加仓|减仓|止盈|止损|风控)触发|止损信号"
)
# DAV-2469 P1: 括号/顿号并列列表里的「主体 + 金额」。
_MODEL_LIST_SUBJECT = re.compile(
    r"[\s*_`（(]*([\u4e00-\u9fffA-Za-z]{2,20}?)\s*"
    r"(?:主力(?:资金)?|超大单|大单|中单|小单|总资金|资金|净额|净流入|净流出|"
    r"流入|流出|订单分组|订单)*\s*[+\-]?\s*$"
)
# 这些片段是口径/指标/泛称，不是并列列表的主体名。
_MODEL_LIST_SUBJECT_REJECT = (
    "主力", "大单", "超大单", "中单", "小单", "净额", "净流入", "净流出",
    "流入", "流出", "资金", "合计", "总计", "累计", "个股", "全市场",
    "两市", "今日", "当日", "单日", "本日", "区间", "其中", "分别", "依次",
    "约", "大约", "左右", "超过", "超", "低于", "突破", "阶段", "数据",
    "指标", "占比", "排名", "金额", "数值", "读数", "单位", "亿元", "万元",
    "均为", "均", "共", "录得", "达到", "达", "约为", "为", "仅", "该", "其",
    "市场", "总额", "成交额", "同花顺", "东财", "东方财富", "新浪", "腾讯",
    "万得", "雪球", "交易所", "上交所", "深交所",
    "较前一日的", "较前一日", "前一日", "相比", "相较于", "相较", "此前",
    "上一", "前一",
    "日内", "全天", "盘中", "收盘", "同期", "当前", "连续", "三日", "两日",
    "实际", "昨日", "近",
)
_MODEL_BULLET_SUBJECT = re.compile(
    r"^[ \t>]*(?:[-*+]|\d+[.、)])\s+\**([^*：:\n]{2,20}?)\**\s*[：:]"
)
_MODEL_SECTOR_SECTION = re.compile(r"板块|行业|全市场|两市|市场资金|资金流向排名")
_MODEL_GENERIC_SUBJECT_SUFFIX = re.compile(
    r"(?:特征|格局|定位|地位|分析|总结|结论|概览|情况|变化|表现|数据|流向)$"
)
# DAV-2469 P3c: 「序列分别为 / 分别录得 / 依次为」之后的逐日值清单。
_MODEL_SERIES_CUE = re.compile(
    r"(?:序列)?分别(?:录得|录|为|达|是|流入|流出|增至|下降至|报)?|"
    r"依次(?:录得|为|报)?|序列为"
)
# 「从 A 递减至 B，再到 C」的数值按同句日期绑定。
_MODEL_TRANSITION_CHAIN = re.compile(
    r"(?:从|由)\s*([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s*亿(?:元)?(?!股|手|份)"
    r"[^\n。；;]{0,12}?(?:递减|缩减|降[至到]|下降|回落|减少|减至|收窄)[至到]?\s*"
    r"([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s*亿(?:元)?(?!股|手|份)"
    r"(?:[^\n。；;]{0,12}?再到\s*([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s*亿(?:元)?)?"
)
_MODEL_COMPONENT_ITEM = re.compile(
    r"超大单|大单|中单|小单|主力|板块|行业|概念|可比公司|同行|龙头"
)
_MODEL_LOOKBACK = re.compile(
    r"创(?:出|下)?|峰值|新高|新低|最高|最低|最大|最小|极值"
)
_MODEL_COMPONENT_LABEL = re.compile(r"特大单|超大单|(?<!最)大单|中单|小单")
_MODEL_RELATIVE_WINDOW_PART = re.compile(
    rf"[（(]\s*(前|后)\s*({_INTERVAL_NUM})\s*(?:个?交易日|日)\s*[）)]"
)
_MODEL_PEAK_NOTE = re.compile(
    rf"^(?:元)?[ *_\x60]*[（(]\s*(?:近\s*)?{_INTERVAL_NUM}\s*日\s*(?:峰值|极值)\s*[）)]"
)
_MODEL_DAY_TRANSITION = re.compile(r"转(?:为|成)\s*(?:当日|单日)\s*[*_\x60]*$")
_MODEL_PARENT_WINDOW = re.compile(rf"({_INTERVAL_NUM})\s*日窗口\s*[：:]")


def _model_has_own_amount(segment: str) -> bool:
    """DAV-2388 #1: 片段自带一笔金额（亿/万）——它是一个独立读数。"""
    return bool(_MODEL_YI_NUMBER.search(segment) or _MODEL_WAN_NUMBER.search(segment))


def _normalise_model_signs(text: str) -> str:
    # En dash remains a range separator; U+2212 is an arithmetic minus.
    text = text.translate(str.maketrans({"−": "-", "－": "-"}))
    # DAV-2386 #2: 报告里的 `$-0.5733$` / `（$r0\_net$）` 若不还原，r0_net 模式
    # 完全匹配不到个股自己的数字，整份报告只能 not_checked。
    return _MODEL_INLINE_MATH.sub(
        lambda match: match.group(1).replace("\\_", "_"), text
    )


def _model_line_labels(text: str) -> dict[int, str]:
    """Track Markdown heading/list/table scope without leaking into siblings."""
    headings: list[tuple[int, str]] = []
    items: list[tuple[int, str]] = []
    table_header = ""
    bold_label = ""
    labels: dict[int, str] = {}
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        heading = re.match(r"^(#{1,6})\s+(.+)", stripped)
        item = re.match(r"^(\s*)(?:\d+[.、)]|[-*])\s+(.+)", line)
        if heading:
            depth = len(heading.group(1))
            headings = [h for h in headings if h[0] < depth]
            headings.append((depth, heading.group(2)))
            items, table_header, bold_label = [], "", ""
        elif item:
            indent = len(item.group(1))
            items = [entry for entry in items if entry[0] < indent]
            items.append((indent, item.group(2)))
            table_header, bold_label = "", ""
        elif stripped.startswith("|"):
            if not table_header:
                table_header = stripped
        elif stripped:
            table_header = ""
            if re.fullmatch(r"\*\*[^*]+\*\*", stripped):
                bold_label = stripped
            elif not line[:1].isspace():
                items = []
                bold_label = ""
        labels[offset] = " ".join([
            *(label for _, label in headings),
            *(label for _, label in items), table_header, bold_label,
        ])
        offset += len(line)
    return labels


def _model_table_cells(line: str, offset: int) -> list[tuple[int, int, str]]:
    pipes = [index for index, char in enumerate(line) if char == "|"]
    cells = [(offset + left + 1, offset + right, line[left + 1:right].strip()) for left, right in zip(pipes, pipes[1:])]
    if pipes and line[pipes[-1] + 1:].strip():
        cells.append((offset + pipes[-1] + 1, offset + len(line.rstrip("\r\n")), line[pipes[-1] + 1:].strip()))
    return cells


def _model_table_role(header: str) -> str:
    if re.search(r"前提|条件|阈值|门槛", header):
        return "premise"
    if _model_bare_table_field(header):
        return "label"
    if re.search(r"日期|时点|时间|分析日|交易日|数据日|截至", header):
        return "time"
    if re.fullmatch(r"(?:对象|证券|标的|股票|个股)(?:代码|名称)?[A-Za-z0-9]*", re.sub(r"[\s*`]", "", header)):
        return "subject"
    return "label"


def _model_table_group(header: str) -> str:
    return re.sub(
        r"资金数据|数据表现|实际值|资金|数据|主力|净额|数值|读数|时点|日期|时间|"
        r"分析日|交易日|数据日|前提|条件|截至|对象|证券|标的|股票|个股|代码|名称|[\s*`()（）\[\]：:]", "", header,
    )


def _model_table_owner(
    column: int, headers: list[str], roles: list[str], data_columns: list[int],
) -> int | None:
    if not data_columns:
        return None
    group = _model_table_group(headers[column]) if column < len(headers) else ""
    grouped = [i for i in data_columns if group and i < len(headers) and _model_table_group(headers[i]) == group]
    if len(grouped) == 1:
        return grouped[0]
    matching_headers = [i for i, header in enumerate(headers) if i < len(roles) and roles[i] == "label" and group and _model_table_group(header) == group]
    if matching_headers or (
        re.fullmatch(r"[A-Za-z0-9]+", group)
        and any(i < len(headers) and re.fullmatch(r"[A-Za-z0-9]+", _model_table_group(headers[i])) for i in data_columns)
    ):
        # An explicitly grouped context is not reassigned when its value is
        # empty. Otherwise another column's current point/premise leaks over.
        return None
    distance = min(abs(i - column) for i in data_columns)
    nearest = [i for i in data_columns if abs(i - column) == distance]
    if len(nearest) == 1:
        return nearest[0]
    same_role = [i for i, role in enumerate(roles) if role == roles[column]]
    # Before-value and after-value column layouts have opposite tie direction.
    # A genuinely ambiguous middle context does not bind either value.
    if any(i < data_columns[0] for i in same_role):
        return max(nearest)
    if any(i > data_columns[-1] for i in same_role):
        return min(nearest)
    return None


def _model_table_row_scopes(
    cells: list[tuple[int, int, str]], headers: list[str],
) -> list[dict[str, Any]]:
    roles = [_model_table_role(headers[i]) if i < len(headers) else "label" for i in range(len(cells))]
    values = [
        i for i, (_, _, content) in enumerate(cells)
        if _MODEL_YI_NUMBER.search(content) or (
            i < len(headers) and _model_bare_table_field(headers[i])
            and _MODEL_TABLE_AMOUNT.fullmatch(content)
        )
    ]
    # Ownership follows the table layout, not just cells containing amounts.
    # An empty/unavailable data slot still owns its timestamp/premise; omitting
    # it lets an unnamed repeated group's context leak into a neighboring fact.
    data_columns = [
        i for i, role in enumerate(roles) if role == "label" and (
            i in values or (i < len(headers) and re.search(
                r"资金数据|数据表现|实际值|数值|读数|净额|^数据", headers[i],
            ))
        )
    ]
    row_date = next((
        content for i, (_, _, content) in enumerate(cells)
        if i < len(headers) and headers[i].strip(" *_`") in {"日期", "交易日"}
        and _iter_model_dates(content)
    ), "")
    bound = {
        i: _model_table_owner(i, headers, roles, data_columns)
        for i, role in enumerate(roles) if role in {"time", "premise", "subject"}
    }
    # A leading 若/如果 label cell adjacent to a value conditions it like an
    # explicit premise column (分类标签列的显式若).
    conditional_label = {
        i for i, (_, _, content) in enumerate(cells)
        if i not in values and roles[i] == "label" and re.match(r"若|如果", content)
    }
    for i in conditional_label:
        # These generic category headers are not data-group names. Bind the
        # explicit condition by column geometry, just like a premise column.
        premise_headers = list(headers)
        if i < len(premise_headers):
            premise_headers[i] = ""
        premise_roles = list(roles)
        premise_roles[i] = "premise"
        owner = _model_table_owner(i, premise_headers, premise_roles, data_columns)
        bound[i] = owner
    scopes: list[dict[str, Any]] = []
    for column in values:
        start, end, content = cells[column]
        times = row_date or " ".join(
            cells[i][2] for i, owner in bound.items()
            if owner == column and roles[i] == "time"
        )
        premises = " ".join(
            cells[i][2] for i, owner in bound.items()
            if owner == column and (roles[i] == "premise" or i in conditional_label)
        )
        subject = " ".join(cells[i][2] for i, owner in bound.items() if owner == column and roles[i] == "subject")
        subject_bound = any(owner == column and roles[i] == "subject" for i, owner in bound.items())
        leading_labels = " ".join(
            c[2] for i, c in enumerate(cells)
            if i < column and i not in values and roles[i] == "label"
        )
        field_label = ""
        if column and column - 1 not in values and roles[column - 1] == "label":
            prior = cells[column - 1][2]
            if re.search(r"主力|净额|累计|合计|\d+\s*日", prior):
                field_label = prior
        scopes.append({
            "start": start, "end": end, "content": content, "time": times,
            "header": headers[column] if column < len(headers) else "",
            "role": roles[column],
            "premise": premises, "labels": leading_labels,
            "leading_labels": leading_labels, "field_label": field_label,
            "subject": subject, "subject_bound": subject_bound,
        })
    return scopes


def _model_table_scopes(text: str) -> dict[int, list[dict[str, Any]]]:
    """Bind date/premise columns to values in the same Markdown row only."""
    rows: dict[int, list[dict[str, Any]]] = {}
    headers: list[str] = []
    previous: list[tuple[int, int, str]] = []
    previous_offset = 0
    offset = 0
    for line in text.splitlines(keepends=True):
        if not line.lstrip().startswith("|"):
            headers, previous = [], []
        else:
            cells = _model_table_cells(line, offset)
            if cells and all(re.fullmatch(r":?-+:?", cell[2]) for cell in cells):
                headers = [cell[2] for cell in previous]
                rows[previous_offset] = []
            else:
                rows[offset] = _model_table_row_scopes(cells, headers)
                previous, previous_offset = cells, offset
        offset += len(line)
    return rows


_MODEL_TABLE_AMOUNT = re.compile(rf"[ \t*_\x60$]*({_MODEL_NUMBER})[ \t*_\x60$]*")


def _model_bare_table_field(header: str) -> str | None:
    if "亿" not in header:
        return None
    if _MODEL_OWN_NET_LABEL.search(header):
        return "r0_net"
    if re.search(r"netamount|总资金净额", header, re.IGNORECASE):
        return "netamount"
    return None


def _model_is_conditional(
    clause: str, sentence_prefix: str, labels: str, requested_as_of: str | None,
    table_scope: Mapping[str, Any] | None = None,
) -> bool:
    # Current facts override ordinary labels, never a bound explicit premise.
    content = clause
    point = ""
    if table_scope:
        content = table_scope["content"]
        point = table_scope["time"] + " " + table_scope["field_label"]
        labels += " " + table_scope["labels"]
        sentence_prefix = table_scope["prefix"]
        if table_scope["role"] == "premise" or re.search(r"若|如果", table_scope["premise"]):
            return True
    # DAV-2469 P2: 「触发条件/预警阈值」等显式情景即使带「当日」措辞，也不是
    # 实际读数；但不能用章节级 labels 把整节实际读数都判成条件值（返修 🟡-3）。
    if _MODEL_EXPLICIT_CONDITION.search(sentence_prefix):
        return True
    if _MODEL_TRIGGER_THRESHOLD.search(content) and (
        _MODEL_TRIGGER_CONSEQUENCE.search(content)
        or _MODEL_TRIGGER_CONSEQUENCE.search(sentence_prefix)
        or _MODEL_TRIGGER_CONSEQUENCE.search(labels)
        or _MODEL_TRIGGER_INVALIDATION.search(content)
        or _MODEL_TRIGGER_INVALIDATION.search(sentence_prefix)
    ):
        return True
    if table_scope and _MODEL_EXPLICIT_CONDITION.search(
        table_scope.get("premise") or ""
    ):
        return True
    header = re.match(r"^([^：:]*[：:])(.*)$", content, re.DOTALL)
    if header and _MODEL_CONDITION.search(header.group(1)) and not re.search(r"若|如果", header.group(1)):
        content = header.group(2)
        labels += " " + header.group(1)
    if _MODEL_CONDITION.search(content) or re.search(r"若|如果", sentence_prefix):
        return True
    current = bool(_MODEL_CURRENT.search(content + " " + point) or _MODEL_SELECTED_READING.search(content))
    if requested_as_of and not current:
        current = any(
            _resolve_model_date(year, month, day, requested_as_of) == requested_as_of
            for _, _, year, month, day in _iter_model_dates(content + " " + point)
        )
    # A current measurement overrides inherited hypothesis/forecast headings,
    # not an explicit "若今日..." condition in the sentence itself.
    support_scenario = bool(
        _MODEL_SUPPORT_SCENARIO.match(content)
        or _MODEL_SUPPORT_SCENARIO.match(sentence_prefix)
        or _MODEL_SUPPORT_SCENARIO.match(labels)
    )
    return not current and (
        support_scenario or bool(_MODEL_CONDITION.search(labels))
    )


def _model_other_field(prefix: str) -> bool:
    """Reject explicit component ownership, retain ambiguous 主力/大单 claims."""
    clean = re.sub(r"[*`\s]", "", prefix)
    if _model_main_large_order_net_owns_amount(clean):
        return False
    other = [(clean.rfind(name), name) for name in _MODEL_OTHER_FIELDS if name in clean]
    if not other:
        return False
    pos, name = max(other)
    main = list(re.finditer(r"(?<!非)主力(?:资金)?(?:[^，,。；;]{0,8}?)?(?:净额|净流入|净流出)", clean))
    if not main:
        return True
    last_main = main[-1]
    if pos < last_main.end():
        return False
    if name in {"中单", "小单", "总净额", "netamount", "同花顺大单", "非主力"}:
        return True
    if name in _FIELD_ALIASES and _FIELD_ALIASES[name] == "netamount":
        return True
    # Merely saying 主力大单 / 主力(超大单+大单) is ambiguous: compare.
    return bool(re.search(r"由|计入|贡献|分量|分别|即|其中|[/／]", clean[last_main.start():]))


def _model_component_owns_amount(prefix: str) -> bool:
    """Reject a value whose nearest local label is an order-size component."""
    clean = re.sub(r"[*`\s]", "", prefix)
    clean = re.sub(r"[（(][^()（）]*[%％][^()（）]*[）)]", "", clean)
    components = list(_MODEL_COMPONENT_LABEL.finditer(clean))
    if not components:
        return False
    last_component = components[-1]
    main_labels = list(_MODEL_OWN_NET_LABEL.finditer(clean))
    if main_labels and main_labels[-1].end() > last_component.end():
        return False
    before_component = clean[:last_component.start()]
    if re.search(r"(?:受|被|因|由|按|与|和|及|以及)$", before_component):
        return False
    return bool(
        re.fullmatch(
            r"(?:的)?(?:净额|净流[入出]额?|资金)?"
            r"(?:为|是|录得|达到|约|超)?",
            clean[last_component.end():],
        )
    )


def _model_code_subjects(text: str) -> list[tuple[int, str]]:
    """Separate security identifiers from amounts before subject inheritance."""
    found: list[tuple[int, str]] = []
    for match in re.finditer(
        r"(?<![A-Za-z0-9.])(?:SH|SZ|BJ)?(\d{6})(?:\.(?:SH|SZ|BJ))?(?![A-Za-z0-9.])",
        text, re.IGNORECASE,
    ):
        code = match.group(1)
        if match.group(0) == code:
            tail = text[match.end():].lstrip(" \t（(）)[]*`")
            if re.match(r"(?:单位[：:为]?\s*)?(?:万亿|万元?|亿元?|元|美元|港元|股|手|%|％)", tail):
                continue
            leader = text[max(0, match.start() - 32):match.start()]
            if re.search(
                r"(?:成交额|金额|净额|市值|资金|价格|现金|流入|流出|总额)"
                r"(?:(?:大约|预计|预估|合计|累计|达到|接近|为|约|是|达)|[：:\s（(])*$",
                leader,
            ):
                continue
        found.append((match.start(1), code))
    return found


def _model_security_names(text: str) -> dict[str, str]:
    """Use the existing offline name lexicon, never a quote/name provider."""
    from tradingagents.dataflows.social.entity_resolver import BUILTIN_EQUITY_ENTITIES

    names = {
        name: entity.symbol[:6]
        for entity in BUILTIN_EQUITY_ENTITIES
        for name in (entity.standard_name, *entity.aliases)
        # These names also identify data vendors; code mentions disambiguate them.
        if name not in {"东方财富", "东财"}
    }
    # Reports may supply names outside the built-in sample lexicon themselves.
    code_positions = dict(_model_code_subjects(text))
    for match in re.finditer(r"([\u4e00-\u9fffA-Za-z]{2,12})[（(]\s*(\d{6})(?:\.[A-Z]{2})?\s*[）)]", text, re.IGNORECASE):
        if code_positions.get(match.start(2)) == match.group(2):
            names[match.group(1)] = match.group(2)
    return names


def _model_active_board_subject_positions(
    clause_prefix: str, local_start: int,
) -> list[int]:
    """Return sentence-relative starts of board subjects owning the tail amount."""
    active: list[int] = []
    for match in _MODEL_MARKET_BOARD_SUBJECT.finditer(clause_prefix):
        after = clause_prefix[match.end():]
        if _MODEL_BOARD_BACKGROUND_MODIFIER.match(after):
            continue
        amounts = list(_MODEL_ANY_YI_AMOUNT.finditer(after))
        if amounts:
            # Once the board subject closes over an earlier amount, every gap
            # between adjacent amounts and the tail after the last amount must
            # continue the same metric transition; any break permanently ends
            # this board subject's scope so a later 「变为/转为/至」 cannot
            # resurrect it.
            segments = [
                after[amounts[i].end():amounts[i + 1].start()]
                for i in range(len(amounts) - 1)
            ]
            segments.append(after[amounts[-1].end():])
            if not all(_MODEL_BOARD_AMOUNT_CONTINUATION.match(seg) for seg in segments):
                continue
        active.append(local_start + match.start())
    return active


def _model_subject_is_other(
    text: str, sent_start: int, clause_start: int, number_start: int,
    symbol: str | None, names: Mapping[str, str],
) -> bool:
    clause_prefix = text[clause_start:number_start]
    if re.search(r"指数(?:整体)?(?:主力|资金|净流[入出])", clause_prefix):
        return True
    if not symbol:
        if any(marker in clause_prefix for marker in _OUT_OF_SCOPE_MARKERS):
            return True
        board_positions = _model_active_board_subject_positions(clause_prefix, 0)
        if not board_positions:
            return False
        own_positions = [m.start() for m in _MODEL_OWN_SUBJECT.finditer(clause_prefix)]
        own_positions.extend(m.start() for m in _MODEL_ANAPHORIC_SUBJECT.finditer(clause_prefix))
        return not own_positions or board_positions[-1] > max(own_positions)
    code_match = re.search(r"\d{6}", symbol)
    target = code_match.group() if code_match else symbol
    prefix = text[sent_start:number_start]
    subjects = _model_code_subjects(prefix)
    if names:
        # Leftmost, longest names consume their whole span. A short target alias
        # inside another security's full name is not an independent mention.
        name_pattern = "|".join(re.escape(name) for name in sorted(names, key=lambda name: (-len(name), name)))
        for match in re.finditer(name_pattern, prefix):
            name = match.group()
            # An unknown extended company name is not confirmation of a short
            # alias embedded in it. Do not invent the unknown company's ticker.
            if len(name) <= 2 and re.match(r"股份|集团|科技|公司|控股|国际|银行|证券|药业|电力|电子|工业|能源|实业|化学|材料|医药", prefix[match.end():]):
                continue
            subjects.append((match.start(), names[name]))
    explicit_targets = list(subjects)
    subjects.extend((m.start(), "other") for m in _MODEL_OTHER_SUBJECT.finditer(prefix))
    subjects.extend((m.start(), target) for m in _MODEL_OWN_SUBJECT.finditer(prefix))
    for match in _MODEL_ANAPHORIC_SUBJECT.finditer(prefix):
        prior = [item for item in explicit_targets if item[0] < match.start()]
        ref = max(prior, key=lambda item: item[0])[1] if prior else target
        subjects.append((match.start(), ref))
    local_start = clause_start - sent_start
    board_positions = _model_active_board_subject_positions(clause_prefix, local_start)
    clause_explicit_targets = [
        pos for pos, code in explicit_targets if pos >= local_start and code == target
    ]
    clause_own_positions = [
        pos for pos, code in subjects if pos >= local_start and code == target
    ]
    # Explicitly naming this security in the clause is authoritative even when
    # a peer/sector preceded it in the same sentence, unless a market board
    # subject subsequently owns the amount (e.g. 「中芯国际（688981.SH）所在
    # 科创板主力净流出20.37亿元。」).
    if clause_explicit_targets and (
        not board_positions or max(clause_own_positions) > board_positions[-1]
    ):
        return False
    subjects.extend(
        (local_start + m.start(), "other")
        for m in _MODEL_SW_INDUSTRY_SUBJECT.finditer(clause_prefix)
    )
    subjects.extend((pos, "other") for pos in board_positions)
    return bool(subjects and max(subjects, key=lambda item: item[0])[1] != target)


def _model_bound(prefix: str, suffix: str) -> str | None:
    prefix = re.sub(r"[*`\s]", "", prefix)
    suffix = re.sub(r"[*`\s]", "", suffix)
    if _MODEL_UPPER_BOUND_NEGATED.search(prefix) or suffix.startswith(("以内", "以下")):
        return "upper"
    if _MODEL_LOWER_BOUND.search(prefix) or suffix.startswith("以上"):
        return "lower"
    if _MODEL_UPPER_BOUND.search(prefix):
        return "upper"
    return None


def _model_value_matches(
    mention: Mapping[str, Any], structured: Decimal, tolerance: Decimal,
) -> bool:
    model = mention["value"]
    bound = mention.get("comparison")
    if bound:
        # DAV-2373 #2: 「绝对净额均在0.25亿元以内」约束的是 |净额|，负净额同样
        # 满足，不能因为上界写成正数就要求同方向。
        # DAV-2383 #1: 这个豁免只对上界且显式绝对量成立；下界（超过/超/大于）
        # 无论 scope 为何都必须同向，否则「净流出幅度超过1.2亿元」会被放行。
        if bound == "lower" or mention.get("bound_scope") != "magnitude":
            same_direction = (structured > 0) == (model > 0) and (structured < 0) == (model < 0)
            if not same_direction:
                return False
        if bound == "lower":
            return abs(structured) >= abs(model) - tolerance
        return abs(structured) <= abs(model) + tolerance
    return abs(structured - model) <= tolerance


def _iter_model_dates(segment: str) -> list[tuple[int, int, int | None, int, int]]:
    """Return (start, end, year|None, month, day) for explicit dates in segment."""
    found: list[tuple[int, int, int | None, int, int]] = []
    for match in _MODEL_DATE_YMD.finditer(segment):
        year, month, day = (int(g) for g in match.groups())
        found.append((match.start(), match.end(), year, month, day))
    for match in _MODEL_DATE_MD_CN.finditer(segment):
        month, day = (int(g) for g in match.groups())
        found.append((match.start(), match.end(), None, month, day))
    for match in _MODEL_DATE_MD_NUM.finditer(segment):
        month, day = (int(g) for g in match.groups())
        found.append((match.start(), match.end(), None, month, day))
    found.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    deduped: list[tuple[int, int, int | None, int, int]] = []
    occupied = -1
    for item in found:
        if item[0] < occupied:
            continue
        try:
            datetime(item[2] or 2000, item[3], item[4])
        except ValueError:
            continue
        deduped.append(item)
        occupied = item[1]
    return deduped


def _mask_spans(segment: str, spans: list[tuple[int, int]]) -> str:
    """Blank out date spans so interval patterns cannot re-read them."""
    chars = list(segment)
    for start, end in spans:
        for idx in range(max(0, start), min(len(chars), end)):
            chars[idx] = " "
    return "".join(chars)


def _resolve_model_date(
    year: int | None,
    month: int,
    day: int,
    requested_as_of: str | None,
) -> str | None:
    """Resolve a prose date to ``YYYY-MM-DD``; month-day only when no as-of."""
    if year is not None:
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None
    asof = _normalise_date_text(requested_as_of) if requested_as_of else None
    if asof:
        anchor_year = int(asof[:4])
        for candidate_year in (anchor_year, anchor_year - 1):
            try:
                candidate = datetime(candidate_year, month, day).date()
            except ValueError:
                return None
            if candidate.isoformat() <= asof:
                return candidate.isoformat()
        return None
    return f"{month:02d}-{day:02d}"


def _model_is_comparison_reference_date(prefix: str, date_start: int) -> bool:
    """Identify a date used only as a comparison reference."""
    before_date = prefix[:date_start]
    if _MODEL_COMPARISON_DATE_PREFIX.search(before_date):
        return True
    span = _model_enclosing_paren_span(prefix, date_start)
    if span is None:
        return False
    return bool(_MODEL_COMPARISON_NOTE.search(prefix[span[0] + 1:date_start]))


_MODEL_SENTENCE_LEAD_PREFIX = re.compile(r"^\s*(?:[-*+]\s+)?[*_\x60]*$")
_MODEL_PREFIX_DATE_SHIFT = re.compile(
    r"今日|本日|今天|本交易日|分析日|最新|目前|当前|当下|如今|现在|现阶段|眼下|"
    r"截至|截止|此前|之前|昨日|昨天|前日|上日|"
    r"(?:前|上|下|后)(?:一|1)?(?:个)?(?:交易)?日|(?:前|后)一天|"
    r"次日|次交易日|次个交易日|翌日|隔日|隔天|第二天|T\s*\+\s*1|"
    r"随后|此后|之后|而后|其后|后续|紧接着",
    re.IGNORECASE,
)
_MODEL_PREFIX_OWN_MAIN = re.compile(r"(?<!非)主力")
_MODEL_PREFIX_AUX_LABEL = re.compile(r"成交额|成交金额|流通盘|总股本|流通市值|总市值|市值")


def _model_prefix_lead_date_with_component_amounts(
    prefix: str, value_prefix: str, *, clause: str | None = None
) -> tuple[int | None, int, int] | None:
    """Bind a clause to a sentence-opening date when prefix amounts are components only.

    Handles single-date narratives such as:
    - ``12-23 小单 +1.0848亿元为5日最大承接，但当日主力净流出 -0.9820亿元``
    - ``12-23 是 5 日中唯一大单也呈净流出的交易日（-0.5773 亿），主力净流出规模最小（-1.5187 亿）``

    Never hijacks multi-day rolling/cumulative windows in the current clause
    (including trailing parentheticals such as ``（近5日累计）``), never
    crosses temporal-shift expressions, and rejects any prefix that mentions
    main-force readings (including ``万元`` tail segments) or whose local
    clause attributes an amount to a non-component/auxiliary label.
    """
    window_text = clause if clause is not None else value_prefix
    if (
        _MODEL_DIRECT_WINDOW.search(window_text)
        or _MODEL_EXPLICIT_WINDOW.search(window_text)
        or _MODEL_INTERVAL_TRADE_DAYS.search(window_text)
        or _MODEL_INTERVAL_NEAR_DAYS.search(window_text)
        or _MODEL_INTERVAL_BARE_DAYS.search(window_text)
        or _MODEL_CUMULATIVE.search(window_text)
        or _MODEL_PRIOR_TOTAL.search(window_text)
    ):
        return None
    if _iter_model_date_ranges(prefix):
        return None
    dates = _iter_model_dates(prefix)
    if len(dates) != 1:
        return None
    date_start, date_end, year, month, day = dates[0]
    if not _MODEL_SENTENCE_LEAD_PREFIX.match(prefix[:date_start]):
        return None
    if _model_is_comparison_reference_date(prefix, date_start):
        return None
    if _MODEL_PREFIX_DATE_SHIFT.search(prefix[date_end:] + value_prefix):
        return None
    after_date = prefix[date_end:]
    if _MODEL_PREFIX_OWN_MAIN.search(after_date) or _MODEL_OWN_NET_MARKER.search(after_date):
        return None
    yi_matches = list(_MODEL_YI_NUMBER.finditer(prefix))
    if not yi_matches:
        return None
    cursor = date_end
    for yi_match in yi_matches:
        local_prefix = prefix[cursor:yi_match.start()]
        local_clause = re.split(r"[，,；;]", local_prefix)[-1]
        if _MODEL_OWN_NET_LABEL.search(local_clause):
            return None
        comp_matches = list(_MODEL_COMPONENT_LABEL.finditer(local_clause))
        if not comp_matches:
            return None
        if _MODEL_PREFIX_AUX_LABEL.search(local_clause[comp_matches[-1].end():]):
            return None
        cursor = yi_match.end()
    return year, month, day


def _date_context(
    text: str,
    sent_start: int,
    sent_end: int,
    clause_start: int,
    clause_end: int,
    number_start: int | None = None,
) -> tuple[int | None, int, int, str] | None:
    """Find the explicit date bound to a value mention.

    The mention's own clause is authoritative (per DAV-1291 F1 同一子句). When
    the clause carries no date, fall back to the date in the adjacent prefix or
    suffix segment of the same sentence only when that segment contains no
    other 亿 value of its own (e.g. ``在9月24日，主力净流入1.09亿``).

    The fourth element reports where the date came from (``clause`` /
    ``header`` / ``prefix`` / ``suffix``); DAV-2373 #3/#5 need to tell a date
    inside the claim from a date in the following clause.
    """
    clause = text[clause_start:clause_end]
    dates = _iter_model_dates(clause)
    if dates:
        # Separate value/date pairs may share a clause (e.g. joined with 、).
        # A following peer's date cannot take ownership of the preceding value.
        if number_start is not None:
            preceding = [d for d in dates if clause_start + d[0] < number_start]
            if preceding:
                dates = preceding
            else:
                # DAV-2469 P4a: 「5 日累计 -4.5418 亿元（受 11月03日-05日
                # 大额净流出拖累）」是期后解释，不是本金额的窗口末日。
                first = dates[0]
                enclosing = _model_enclosing_paren(clause, first[0])
                if enclosing and re.search(
                    r"受|拖累|影响|原因|由于|因为|主要|其中|反映", enclosing
                ):
                    dates = []
                else:
                    dates = dates[:1]
        if not dates:
            return None
        _, _, year, month, day = dates[-1]
        return year, month, day, "clause"
    # Scope header: a sentence-initial clause ending in a colon (``5日累计：``
    # or ``9月24日：``) binds every value listed after it, even when later
    # clauses carry their own 亿 numbers.
    sentence = text[sent_start:sent_end]
    colon_pos = min(
        (pos for m in ("：", ":") if (pos := sentence.find(m)) != -1),
        default=-1,
    )
    if 0 <= colon_pos < clause_start - sent_start:
        header = sentence[: colon_pos + 1]
        dates = _iter_model_dates(header)
        if dates:
            _, _, year, month, day = dates[-1]
            return year, month, day, "header"
    prefix = text[sent_start:clause_start]
    if prefix.strip():
        if not _MODEL_YI_NUMBER.search(prefix):
            dates = [
                date for date in _iter_model_dates(prefix)
                if not _model_is_comparison_reference_date(prefix, date[0])
            ]
            if dates:
                _, _, year, month, day = dates[-1]
                return year, month, day, "prefix"
        else:
            value_prefix = text[clause_start:number_start] if number_start is not None else ""
            lead_date = _model_prefix_lead_date_with_component_amounts(
                prefix, value_prefix, clause=clause
            )
            if lead_date is not None:
                return (*lead_date, "prefix")
    suffix = text[clause_end:sent_end]
    if suffix.strip() and not _model_has_own_amount(suffix):
        dates = _iter_model_dates(suffix)
        if dates:
            _, _, year, month, day = dates[0]
            return year, month, day, "suffix"
    return None


def _interval_context(
    text: str,
    sent_start: int,
    sent_end: int,
    clause_start: int,
    clause_end: int,
    amount_start: int | None = None,
) -> tuple[str, int | None, str] | None:
    """Detect generalized interval windows; returns (kind, window_days|None).

    kind ``interval`` carries a concrete N-day window; ``interval_unverifiable``
    covers symbolic ranges (近一月/本周/区间/以来…) with no exact structured
    window, which must be reported as unverifiable rather than mismatch.

    The third element records where the marker was found (``clause`` /
    ``header`` / ``prefix`` / ``suffix``) so a trend stated in a *following*
    clause is not mistaken for this amount's aggregation window (DAV-2373 #5).

    DAV-2412: ``allow_streak_window=False``（prefix/suffix 扫描）把「连续 N 个
    交易日 / 连续 N 日」一并遮掉——与金额隔着从句边界的连续天数措辞不是该
    金额的求和窗口；同从句（``clause``/``header``）扫描保持原口径。
    """

    def scan(
        segment: str,
        *,
        allow_streak_window: bool = True,
        cumulative_limit: int | None = None,
    ) -> tuple[str, int | None] | None:
        masked = _mask_spans(
            segment,
            [(d[0], d[1]) for d in _iter_model_dates(segment)]
            + [(m.start(), m.end()) for m in _iter_model_date_ranges(segment)]
            # DAV-2388 #1: 「连续第 3 个交易日」是连续天数序数，不是窗口。
            + [(m.start(), m.end()) for m in _MODEL_STREAK_ORDINAL.finditer(segment)],
        )
        if not allow_streak_window:
            # DAV-2412: prefix/suffix 与金额隔着从句边界的「连续 N 个交易日/
            # 连续 N 日」是趋势状态描述，不得当作本金额的求和窗口。
            masked = _mask_spans(
                masked,
                [(m.start(), m.end()) for m in _MODEL_STREAK_PHRASE.finditer(masked)],
            )
        for pattern in (
            _MODEL_INTERVAL_TRADE_DAYS,
            _MODEL_INTERVAL_NEAR_DAYS,
            _MODEL_INTERVAL_BARE_DAYS,
        ):
            match = pattern.search(masked)
            if match:
                window = _cn_int(match.group(1))
                if window and window > 0:
                    return "interval", window
        if _iter_model_date_ranges(segment) or _MODEL_INTERVAL_SYMBOLIC.search(masked):
            return "interval_unverifiable", None
        # DAV-2469 P3b: 「累计/合计」只认紧邻数字之前的标签。金额后面的
        # 「（…合计呈现净流出）」是口径解释，不得把单日值改判为累计值。
        cumulative_scope = masked if cumulative_limit is None else masked[:cumulative_limit]
        if _MODEL_CUMULATIVE.search(cumulative_scope):
            return "cumulative", None
        return None

    clause = text[clause_start:clause_end]
    clause_limit = (
        amount_start - clause_start if amount_start is not None else None
    )
    hit = scan(clause, cumulative_limit=clause_limit)
    if hit:
        return hit[0], hit[1], "clause"
    # Scope header (``5日累计：``) binds every value listed after the colon.
    sentence = text[sent_start:sent_end]
    colon_pos = min(
        (pos for m in ("：", ":") if (pos := sentence.find(m)) != -1),
        default=-1,
    )
    if 0 <= colon_pos < clause_start - sent_start:
        hit = scan(sentence[: colon_pos + 1])
        if hit:
            return hit[0], hit[1], "header"
    prefix = text[sent_start:clause_start]
    if prefix.strip() and not _MODEL_YI_NUMBER.search(prefix):
        hit = scan(prefix, allow_streak_window=False)
        if hit:
            return hit[0], hit[1], "prefix"
    suffix = text[clause_end:sent_end]
    if suffix.strip() and not _model_has_own_amount(suffix):
        hit = scan(suffix, allow_streak_window=False, cumulative_limit=0)
        if hit:
            return hit[0], hit[1], "suffix"
    return None


def _model_target_identity(
    symbol: str | None, names: Mapping[str, str],
) -> tuple[str, frozenset[str]]:
    """Return (6-digit code, Chinese names bound to that code) for the symbol."""
    code_match = re.search(r"\d{6}", symbol or "")
    code = code_match.group() if code_match else (symbol or "")
    return code, frozenset(
        name for name, bound in names.items() if code and bound == code
    )


def _model_named_amount_owner(
    owner: str, target_code: str, target_names: frozenset[str],
) -> bool:
    """True when ``owner`` names a subject other than the analysed symbol.

    The captured run may still carry the predicate right before the bracket
    (``主力资金大幅流入银行（…``), so the trailing subject token is taken
    after the last water-mark/field word; anything still containing one is not
    a subject name.
    """
    clean = re.sub(r"[*`\s]", "", owner)
    if not clean:
        return False
    cut = -1
    for key in _MODEL_OWNER_REJECT:
        pos = clean.rfind(key)
        if pos != -1:
            cut = max(cut, pos + len(key))
    if cut > 0:
        clean = clean[cut:]
    if not clean or any(key in clean for key in _MODEL_OWNER_REJECT):
        return False
    if clean in target_names or (target_code and target_code in clean):
        return False
    return bool(_MODEL_SUBJECT_ITEM.fullmatch(clean))


def _model_amount_owner_is_other(
    clause: str, offset: int, target_code: str, target_names: frozenset[str],
) -> bool:
    """DAV-2373 #1: 该金额是否由并列命名主体（板块/行业/并列个股）持有。

    两种高精度形态：

    * ``白酒（+31.89亿元）、保险（+23.72亿元）``——同一子句内多份
      「主体（金额）」配对，当前金额由其中一个非本标的的主体持有；
    * ``半导体、通信设备、汽车零部件主力净流入分别高达88.56亿、76.58亿``
      ——「分别」把金额逐一分配给前面列出的多个主语。

    主句还是本标的时（无命名主体/命名主体就是本标的/只有一个主体）不排除，
    所以未点名的「主力净流入X亿」仍按本标的读数校。
    """
    pairs = list(_MODEL_AMOUNT_OWNER_PAIR.finditer(clause))
    named = [
        pair for pair in pairs
        if _model_named_amount_owner(pair.group(1), target_code, target_names)
    ]
    if len(named) >= 2:
        for pair in named:
            if pair.start(2) <= offset < pair.end(2):
                return True
    if "分别" not in clause:
        return False
    head, _, tail = clause.partition("分别")
    if not tail or not _MODEL_YI_NUMBER.search(tail):
        return False
    items = [item for item in re.split(r"[、,，]", head) if item.strip(" *_`")]
    if len(items) < 2:
        return False
    # 末项可能带着被分配的谓语（「汽车零部件主力净流入」），只留主语。
    items[-1] = re.sub(
        r"(?:主力(?:资金)?|大单|超大单|总资金|资金)?\s*(?:净)?(?:流入|流出|净额|额|资金).*$",
        "", items[-1],
    ).strip(" *_`")
    cleaned = [re.sub(r"[*`\s]", "", item) for item in items if item.strip(" *_`")]
    if len(cleaned) < 2:
        return False
    if any(not _MODEL_SUBJECT_ITEM.fullmatch(item) for item in cleaned):
        return False
    if any(any(key in item for key in _MODEL_OWNER_REJECT) for item in cleaned):
        return False
    if target_code and any(target_code in item for item in cleaned):
        return False
    if any(item in target_names for item in cleaned):
        return False
    return True


def _model_explicit_window_days(amount_prefix: str) -> int | None:
    """DAV-2373 #6: 「5日累计主力净额」在金额前声明的聚合窗口天数。"""
    masked = _mask_spans(
        amount_prefix,
        [(d[0], d[1]) for d in _iter_model_dates(amount_prefix)]
        # DAV-2478：「9月23日至24日」里的「24日」是区间末日，不是 24 日窗口。
        + [(m.start(), m.end()) for m in _iter_model_date_ranges(amount_prefix)],
    )
    match = _MODEL_EXPLICIT_WINDOW.search(masked)
    if not match:
        return None
    window = _cn_int(match.group(1))
    return window if window and window > 0 else None


def _model_clause_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    """Clause span around a value; shared by the pattern and own-net passes."""
    clause_start = max(
        (text.rfind(m, 0, start) for m in ("。", "；", ";", "，", ",", "\n")),
        default=-1,
    ) + 1
    clause_end = min(
        (pos for m in ("。", "；", ";", "，", ",", "\n") if (pos := text.find(m, end)) != -1),
        default=len(text),
    )
    return clause_start, clause_end


def _model_mask_parentheticals(segment: str) -> str:
    """Blank out ``（…）``/``(…)`` composition notes.

    ``主力净额合计（超大单+大单代理口径）：+0.2369 亿元`` 的分量词在括号里，
    它是口径说明、不是金额归属，遮掉后才不会把「超大单/大单」误当最近标签。
    """
    return re.sub(r"[（(][^（()）\n]*[)）]", lambda m: " " * len(m.group(0)), segment)


def _model_enclosing_paren(text: str, pos: int) -> str:
    """Text of the innermost unclosed ``（``/``(`` directly containing ``pos``.

    Used to recognise 逐日拆分说明：``两日主力净流入3亿元（9月23日1亿元、9月24日2亿元）``
    括号里的 1/2 亿元是合计数拆分，不是另一条当日期读数。
    """
    depth = 0
    for index in range(pos - 1, -1, -1):
        char = text[index]
        if char in "。；;\n":
            return ""
        if char in ")）":
            depth += 1
        elif char in "(（":
            if depth == 0:
                return text[index:pos]
            depth -= 1
    return ""


def _model_enclosing_paren_span(text: str, pos: int) -> tuple[int, int] | None:
    """DAV-2469: 返回真正包住 ``pos`` 的最近括号 ``(open, close)``。

    与 :func:`_model_enclosing_paren` 不同，已闭合的括号不会被误当作用域；
    金额后的「（.-4.12 亿元、-6.77 亿元）累计…」只在括号内生效。
    """
    depth = 0
    for index in range(pos - 1, -1, -1):
        char = text[index]
        if char in "。；;\n":
            return None
        if char in ")）":
            depth += 1
        elif char in "(（":
            if depth == 0:
                nested = 0
                for close in range(index, len(text)):
                    current = text[close]
                    if current in "(（":
                        nested += 1
                    elif current in ")）":
                        nested -= 1
                        if nested == 0 and close >= pos:
                            return index, close
                return None
            depth -= 1
    return None


def _model_listed_amount_owner_is_other(
    text: str,
    number_start: int,
    target_code: str,
    target_names: frozenset[str],
) -> bool:
    """DAV-2469 P1: 括号并列列表的金额由紧邻的非本标的主体持有。

    ``硬科技（元件 +46.78 亿、通信设备 +24.86 亿）``、``金融（银行 +44.26
    亿元、保险 +13.83 亿元）`` 这类金额是板块/行业读数；只按紧邻金额的那一项
    主体判断，避免把整句的「主力净流入」口径当成本标的。
    """
    span = _model_enclosing_paren_span(text, number_start)
    if span is None:
        return False
    inner = text[span[0] + 1:span[1]]
    has_multi_item = bool(re.search(r"[、，,;；]", inner))
    before_open = text[max(0, span[0] - 24):span[0]]
    sector_context = bool(re.search(
        r"板块|行业|概念|题材|赛道|同行|可比公司|龙头|板块资金|行业资金",
        before_open,
    ))
    if not has_multi_item and not sector_context:
        # DAV-2469 返修 🟡-1: 单主体括号（「（连续三日主力净流出 -9.99
        # 亿元）」）是标的自身读数，不能仅凭括号内出现名词就排除主体。
        return False
    enclosing = text[span[0] + 1:number_start]
    cut = max(
        (enclosing.rfind(mark) for mark in ("、", "，", ",", ";", "；")),
        default=-1,
    ) + 1
    item = enclosing[cut:]
    match = _MODEL_LIST_SUBJECT.match(item)
    if not match:
        return False
    owner = re.sub(r"[*`\s]", "", match.group(1))
    if not owner or any(key in owner for key in _MODEL_LIST_SUBJECT_REJECT):
        return False
    if owner in target_names or (target_code and target_code in owner):
        return False
    return True


def _model_bullet_amount_owner_is_other(
    text: str,
    line_start: int,
    number_start: int,
    labels: str,
    target_code: str,
    target_names: frozenset[str],
) -> bool:
    """DAV-2469 P1: 板块小节里「**小金属**：主力净流入 +6.49 亿元」的归属。

    只在明确属于板块/行业/全市场的小节里生效；小标题必须短且不是口径指标。
    本标的名称/代码出现在小标题时不排除，保持个股自身读数的可核性。
    """
    if not _MODEL_SECTOR_SECTION.search(labels):
        return False
    match = _MODEL_BULLET_SUBJECT.match(text[line_start:number_start])
    if not match:
        return False
    owner = re.sub(r"[*`\s]", "", match.group(1))
    owner = re.sub(r"[（(].*$", "", owner)
    if not owner or any(key in owner for key in _MODEL_LIST_SUBJECT_REJECT):
        return False
    if _MODEL_GENERIC_SUBJECT_SUFFIX.search(owner):
        return False
    if owner in target_names or (target_code and target_code in owner):
        return False
    return True


def _nearest_date_range(
    segment: str, before: int, *, amount_inside_paren: bool = False,
) -> re.Match[str] | None:
    """DAV-2469 P4a: 一句话有多个窗口时，取紧邻金额之前的显式窗口。"""
    matches = [
        match for match in _iter_model_date_ranges(segment)
        if match.start() < before
        and _date_range_scopes_amount(
            segment, match, before, amount_inside_paren=amount_inside_paren,
        )
    ]
    return matches[-1] if matches else None


def _model_series_scope(
    text: str,
    sent_start: int,
    sent_end: int,
    number_start: int,
    number_end: int,
) -> dict[str, Any] | None:
    """DAV-2469 P3c: 逐日序列项与日期区间/清单对齐。

    两种形态：

    * ``近 5 个交易日（2026-11-13 至 2026-11-19）主力净额序列分别为：
      -4.0168 亿元、+0.7082 亿元、...``——按「分别」后的项序绑定区间内的交易日；
    * ``阶段一（11-13 至 11-16）：...两日集中大额净流入（+3.41 亿元、+2.76
      亿元）``——括号内逐项对应区间内的交易日。

    返回 ``series_start``/``series_end``（模型原文的日期上下文）、``series_index``
    与 ``series_count``；具体交易日由校验器按结构化记录解析，数量不匹配时弃权。
    """
    window = text[sent_start:sent_end]
    local_number = number_start - sent_start

    def build(start: int, end: int, index: int, count: int) -> dict[str, Any] | None:
        dates = _iter_model_dates(window[:start])
        if len(dates) < 2:
            return None
        if count >= 2 and len(dates) > count:
            # 「…两个交易日（11月6日与11月9日）…（v1、v2）」：只取紧邻清单的
            # 最后 count 个日期，别把句首更早的日期也拉进窗口。
            dates = dates[-count:]
        return {
            "series_start": dates[0][2:],
            "series_end": dates[-1][2:],
            "series_index": index,
            "series_count": count,
        }

    cue: re.Match[str] | None = None
    for match in _MODEL_SERIES_CUE.finditer(window[:local_number]):
        cue = match
    if cue is not None:
        cue_end = cue.end()
        while cue_end < local_number and window[cue_end] in "：: \t*_`":
            cue_end += 1
        tail = window[cue_end:]
        stop = tail.find("。")
        if stop != -1:
            tail = tail[:stop]
        comma = tail.find("，")
        if comma != -1 and (
            _MODEL_CUMULATIVE.search(tail[comma:])
            or _MODEL_EXPLICIT_WINDOW.search(tail[comma:])
        ):
            # 枚举清单以「，5日累计净流入达 …」收尾时，合计值不是序列的一项。
            tail = tail[:comma]
        items = list(_MODEL_ANY_YI_AMOUNT.finditer(tail))
        if len(items) >= 2:
            index = next((
                i for i, item in enumerate(items)
                if cue_end + item.start() <= local_number < cue_end + item.end()
            ), None)
            if index is not None:
                return build(cue.start(), local_number, index, len(items))

    span = _model_enclosing_paren_span(text, number_start)
    if span is None:
        return None
    opening, closing = span
    inner = text[opening + 1:closing]
    if _MODEL_COMPONENT_ITEM.search(inner):
        return None
    for segment in re.split(r"[、，,；;]", inner):
        head = re.split(r"[+\-]?\d", segment, maxsplit=1)[0]
        head = head.strip(" \t*_`（）()")
        if head and not any(key in head for key in _MODEL_LIST_SUBJECT_REJECT):
            # 「（工行 -1.91 亿元、招行 -4.55 亿元）」是同一日的多主体列表，
            # 不是逐日序列；各自按所在日期的个股读数核对。
            return None
    items = list(_MODEL_ANY_YI_AMOUNT.finditer(inner))
    if len(items) < 2:
        return None
    local_opening = opening - sent_start
    index = next((
        i for i, item in enumerate(items)
        if local_opening + 1 + item.start() <= local_number < local_opening + 1 + item.end()
    ), None)
    if index is None:
        return None
    return build(local_opening, local_number, index, len(items))


def _model_transition_chain_dates(
    text: str, sent_start: int, sent_end: int,
) -> dict[int, tuple[int | None, int, int] | None]:
    """Date endpoints from this sentence; mark undated multi-value chains ambiguous."""
    sentence = text[sent_start:sent_end]
    match = _MODEL_TRANSITION_CHAIN.search(sentence)
    if match is None:
        return {}
    head = sentence[:match.start()]
    if _MODEL_CUMULATIVE.search(head):
        return {}
    starts = [sent_start + match.start(i) for i in (1, 2, 3) if match[i]]
    dates = [date[2:] for date in _iter_model_dates(head)]
    if len(dates) == len(starts):
        return dict(zip(starts, dates))
    if len(starts) > 2 or len(dates) > 1:
        return dict.fromkeys(starts)
    return {}


def _model_own_net_scope(prefix: str) -> bool:
    """True when the *nearest* label before an amount declares own-stock 净额.

    只认最近标签：``主力净流入 +0.2369 亿元 (超大单+0.2108亿`` 里的 0.2108 是
    分单分量，不是主力净额；``| 主力/大单净额 | 主力净流入 +0.2369 亿元 |`` 的
    0.2369 才算个股自身读数。板块/行业归属由下游 `_model_subject_is_other`
    与 `_model_amount_owner_is_other` 继续排除，此处不改其口径。
    """
    clean = re.sub(r"[*`\s]", "", _model_mask_parentheticals(prefix))
    labels = list(_MODEL_OWN_NET_LABEL.finditer(clean))
    if not labels:
        return False
    others = [(clean.rfind(name), clean.rfind(name) + len(name)) for name in _MODEL_OTHER_FIELDS]
    others = [entry for entry in others if entry[0] != -1]
    if others:
        other_end = max(end for _start, end in others)
        if other_end > labels[-1].start():
            return False
    return True


def _model_own_net_line_starts(
    text: str, line_labels: Mapping[int, str] | None = None
) -> set[int]:
    """DAV-2386 #2: sequence rows whose inherited label declares own-stock net.

    A dated row such as ``- 2026-11-02：+3.86 亿元`` carries no 主力 wording of
    its own; the scope lives in the parent bullet (``近 5 日主力资金净流向
    （`r0_net`）``) or in a heading. Without inheriting that scope the report's
    own numbers are never extracted (``not_checked``). Only rows that actually
    start with a date inherit, so prose inside a labelled bullet
    (``…，3 日累计净买入额达到 +31.18 亿元``) keeps its own semantics.
    """
    if line_labels is None:
        line_labels = _model_line_labels(text)
    starts: set[int] = set()
    offset = 0
    for line in text.splitlines(keepends=True):
        if _MODEL_SEQUENCE_ROW.match(line) and _MODEL_OWN_NET_LABEL.search(
            line_labels.get(offset, "")
        ):
            starts.add(offset)
        offset += len(line)
    return starts


def _model_following_claim_paren(
    text: str, amount_end: int,
) -> tuple[int, int] | None:
    """DAV-2388 #1: 紧跟金额、且自带另一笔金额的括号区间 ``(start, end)``。

    ``-2.927957 亿元（5日累计净流出达 -13.3565 亿元）`` 里括号内是一笔独立读数，
    它的日期与窗口属于那笔读数，不得倒灌回前一个已闭合的单日金额。括号内没有
    金额时（``1.09 亿元（9月24日）``）仍视为同一笔读数的注记，照常绑定。
    """
    index = amount_end
    limit = min(len(text), amount_end + 8)
    while index < limit and text[index] in " \t*_`元整":
        index += 1
    if index >= len(text) or text[index] not in "（(":
        return None
    depth = 0
    for position in range(index, min(len(text), index + 400)):
        char = text[position]
        if char in "。\n":
            return None
        if char in "（(":
            depth += 1
        elif char in ")）":
            depth -= 1
            if depth == 0:
                inner = text[index + 1:position]
                if _MODEL_YI_NUMBER.search(inner) or _MODEL_WAN_NUMBER.search(inner):
                    return index, position + 1
                return None
    return None


def _model_mask_amount_parens(segment: str) -> str:
    """DAV-2388 #1: 遮掉片段内「自带金额」的括号。

    表格单元格 ``-2.927957 亿元 (5日累计 -13.36亿)`` 的括号是另一笔读数，它的
    窗口/日期不得绑到本格金额上；没有金额的括号（``（今日）``）仍照常生效。
    """

    def blank(match: re.Match[str]) -> str:
        if not _model_has_own_amount(match.group(0)):
            return match.group(0)
        return " " * len(match.group(0))

    return re.sub(r"[（(][^（()）\n]*[)）]", blank, segment)


def _model_dated_trend_item_bounds(
    text: str, sent_start: int, number_start: int,
    span: tuple[int, int] | None,
) -> tuple[int, int] | None:
    """Bind parenthesized trend readings whose entries each supply a date."""
    if span is None:
        return None
    opening, closing = span
    lead = text[sent_start:opening]
    if (
        not _MODEL_STREAK_PHRASE.search(lead)
        or not _model_own_net_scope(lead)
        or _MODEL_CUMULATIVE.search(lead)
        or _MODEL_YI_NUMBER.search(lead)
    ):
        return None

    item_start = opening + 1
    item_end = closing
    for delimiter in re.finditer(r"[、，,]", text[item_start:closing]):
        position = opening + 1 + delimiter.start()
        if position > number_start:
            item_end = position
            break
        item_start = position + 1
    if (item_start, item_end) == (opening + 1, closing):
        return None
    item = text[item_start:item_end]
    dates = _iter_model_dates(item)
    if len(dates) != 1:
        return None
    date_start, date_end = dates[0][:2]
    if item[:date_start].strip(" \t*_`"):
        return None
    amount_text = item[date_end:].strip(" \t：:*_`").removesuffix("元")
    if not _MODEL_ANY_YI_AMOUNT.fullmatch(amount_text):
        return None
    return item_start, item_end


def _model_enumerated_item_bounds(
    text: str, sent_start: int, sent_end: int, number_start: int, number_end: int,
) -> tuple[int, int, bool] | None:
    """DAV-2388 #2: 逐日枚举列表的单项作用域 ``(start, end, has_own_date)``。

    两种形态：

    * ``10月19日（-1.44亿元）、10月20日（-1.29亿元）``——每项自带日期；
    * ``（11-02 至 11-06）分别录得 +8.03 亿元、+0.43 亿元``——各项只共享行首
      区间，本身没有日期。

    枚举项不得继承行首的「N 日累计」标签，也不得把区间右端点当成自己的日期。
    返回 ``None`` 表示不是枚举项；``has_own_date`` 为 ``False`` 的项没有归属日，
    硬绑任何一个日期都会制造假拒，由调用方放弃这条读数。
    """
    # 形态 1：金额被括号裹住，且括号前紧贴一个日期（逐日清单项）。
    index = number_start
    while index > sent_start and text[index - 1] in " \t*_`$":
        index -= 1
    if index > sent_start and text[index - 1] in "（(":
        open_pos = index - 1
        back = open_pos
        while back > sent_start and text[back - 1] in " \t：:":
            back -= 1
        window_start = max(sent_start, back - 24)
        dates = _iter_model_dates(text[window_start:back])
        if dates and window_start + dates[-1][1] == back:
            close = min(
                (pos for mark in "）)" if (pos := text.find(mark, number_end)) != -1),
                default=-1,
            )
            item_end = close + 1 if close != -1 else min(sent_end, len(text))
            return window_start + dates[-1][0], item_end, True
    # 形态 2：「分别 / 分别录得 / 依次为」之后的并列项。
    marker: re.Match[str] | None = None
    for match in _MODEL_ENUM_MARKER.finditer(text[sent_start:number_start]):
        marker = match
    if marker is None:
        return None
    marker_end = sent_start + marker.end()
    item_start = marker_end
    for delimiter in _MODEL_ENUM_DELIMITER.finditer(text[marker_end:number_start]):
        item_start = marker_end + delimiter.end()
    if text[item_start:number_start].strip(" \t*_`+\u3000"):
        # 这一项自带标签/窗口措辞（「5日累计净流入达」），是独立读数而非逐日
        # 枚举项，交回常规绑定，不在此排除。
        return None
    item_end = min(sent_end, len(text))
    for delimiter in _MODEL_ENUM_DELIMITER.finditer(text[number_end:item_end]):
        item_end = number_end + delimiter.start()
        break
    return item_start, item_end, bool(_iter_model_dates(text[item_start:number_start]))


def _iter_model_amount_matches(
    text: str, line_labels: Mapping[int, str],
    table_scopes: Mapping[int, list[dict[str, Any]]],
):
    """Yield ``(field, match)`` for field patterns plus own-net scoped amounts.

    The second pass fires where the clause prefix itself names the individual
    stock's own net (汇总表行 / `r0_net` 小标题行), or where a dated sequence
    row inherits that label from its parent bullet. Sector/industry ownership
    and component (超大单/大单/中单/小单) exclusion still apply downstream,
    unchanged.
    """
    covered: set[tuple[int, int]] = set()
    for field, patterns in _FIELD_VALUE_PATTERNS.items():
        for pattern in patterns:
            for match in pattern.finditer(text):
                covered.add((match.start(1), match.end(1)))
                if field == "netamount" and not _model_netamount_has_net_semantics(
                    text, match.start(1), match.end(1),
                ):
                    # DAV-2484: 毛流（总流入/总流出/流入资金/流出资金）不是净额。
                    # 该数字已归 netamount 模式认领，但语义不合格，整条弃权：
                    # 既不得与结构化 netamount 比对，也不得改判成 r0_net。
                    continue
                yield field, match
    for match in _MODEL_ANY_YI_AMOUNT.finditer(text):
        position = (match.start(1), match.end(1))
        if position in covered:
            continue
        clause_start, _ = _model_clause_bounds(text, match.start(), match.end())
        prefix = text[clause_start:match.start(1)]
        if _MODEL_MAIN_LARGE_ORDER_NET.search(prefix):
            covered.add(position)
            yield "r0_net", match
    own_net_lines = _model_own_net_line_starts(text, line_labels)
    for match in _MODEL_ANY_YI_AMOUNT.finditer(text):
        if (match.start(1), match.end(1)) in covered:
            # Already yielded by a field pattern; do not emit the same number
            # twice (it would double the transition endpoint and dedupe keys).
            continue
        line_start = text.rfind("\n", 0, match.start()) + 1
        if line_start in own_net_lines:
            yield "r0_net", match
            continue
        clause_start, _clause_end = _model_clause_bounds(
            text, match.start(), match.end()
        )
        prefix = text[clause_start:match.start(1)]
        span = _model_enclosing_paren_span(text, match.start())
        paren_items: list[re.Match[str]] = []
        if span is not None:
            paren_inner = text[span[0] + 1:span[1]]
            paren_items = list(_MODEL_ANY_YI_AMOUNT.finditer(paren_inner))
        sent_start = max(
            (text.rfind(mark, 0, match.start()) for mark in ("。", "；", ";", "\n")),
            default=-1,
        ) + 1
        if _model_dated_trend_item_bounds(text, sent_start, match.start(1), span):
            yield "r0_net", match
            continue
        if (
            span is not None
            and not _iter_model_dates(paren_inner)
            and len(paren_items) >= 2
            and not _MODEL_COMPONENT_ITEM.search(paren_inner)
            and len(_iter_model_dates(text[sent_start:span[0]])) >= 2
            and _MODEL_OWN_NET_LABEL.search(prefix)
        ):
            # DAV-2469 P3c: 「…两日集中大额净流入（+3.41 亿元、+2.76 亿元）」
            # 或「两个交易日（11月6日与11月9日）…（-4.12 亿元、-6.77 亿元）」
            # 的括号逐项是同一日期序列的独立日值；没有日期区间时不得按
            # 「连续 N 日」把它当区间合计。
            yield "r0_net", match
            continue
        enclosing = _model_enclosing_paren(text, match.start())
        if enclosing and (
            _MODEL_YI_NUMBER.search(enclosing) or _iter_model_dates(enclosing)
        ):
            # 括号内是前一个合计值的逐日拆分（「两日主力净流入3亿元（9月23日
            # 1亿元、9月24日2亿元）」），拆分项不另立一条当期读数。
            continue
        if (
            _MODEL_ANY_YI_AMOUNT.search(prefix)
            and re.search(r"(?:至|到)\s*", prefix[-4:])
            and not _MODEL_AUXILIARY_READING.search(prefix)
        ):
            # 「由 A 亿元缩减至 B 亿元」：B 是过渡句终点值，由
            # `_model_transition_endpoint` 按当期/窗口粒度单独比对，
            # 不能再当成另一条独立日度读数重复入队。
            continue
        if _model_own_net_scope(prefix):
            yield "r0_net", match

    for scopes in table_scopes.values():
        for scope in scopes:
            field = _model_bare_table_field(scope["header"])
            if field and _iter_model_dates(scope["time"]):
                match = _MODEL_TABLE_AMOUNT.fullmatch(text, scope["start"], scope["end"])
                if match:
                    yield field, match


def _model_other_source(prefix: str, earlier: str, header: str) -> bool:
    # Each explicitly labelled source owns its following value. A completed
    # quote cannot claim a later independently attributed amount.
    local = header + " " + prefix
    foreign = list(_MODEL_REFERENCE_SOURCE.finditer(local))
    own = list(_MODEL_OWN_SOURCE.finditer(local))
    if foreign:
        if not own or foreign[-1].start() > own[-1].start():
            return True
        between = local[foreign[-1].end():own[-1].start()]
        # A vendor stated inside the quoted source does not open a new claim.
        return between.count("“") > between.count("”") or between.count('"') % 2 == 1
    if own:
        return False
    if not _MODEL_REFERENCE_SOURCE.search(earlier):
        return False
    if not _MODEL_YI_NUMBER.search(earlier):
        return True
    explicit = (
        _MODEL_ASOF_MARKER.search(prefix)
        or _MODEL_DIRECT_WINDOW.search(prefix)
        or _iter_model_dates(prefix)
        or _MODEL_OWN_NET_MARKER.search(prefix)
        or re.match(r"\s*(?:而|但|然而|不过)", prefix) and _MODEL_OWN_READING.search(prefix)
    )
    return not explicit


def _model_fact_date_is_current(
    prefix: str, date_result: tuple[int | None, int, int, str] | None,
) -> bool:
    # 「11-20 股价上涨，当日净额 X」means 11-20. 「收敛至今日 X」
    # starts a new day even if a historical date precedes it in this clause.
    dates = _iter_model_dates(prefix)
    start = dates[-1][1] if dates else 0
    marker = _MODEL_ASOF_MARKER.search(prefix, start)
    if not marker:
        return False
    return marker.group() != "当日" or date_result is None or date_result[3] == "suffix"


def _model_table_fragment(
    text: str, scope: Mapping[str, Any], number_start: int,
    clause_start: int, clause_end: int,
) -> tuple[int, int]:
    left = max(scope["start"], clause_start)
    right = min(scope["end"], clause_end)
    for separator in _MODEL_TABLE_SPLIT.finditer(text, left, right):
        at = separator.start(1)
        if at < number_start:
            left = at + 1
        else:
            right = at
            break
    return left, right


def _extract_model_mentions(
    text: str | None,
    *,
    requested_as_of: str | None = None,
    symbol: str | None = None,
) -> list[dict[str, Any]]:
    """Extract model 亿 value mentions with date/interval attribution.

    Each mention dict: ``field``, ``value_text``, ``value`` (Decimal), ``kind``
    (daily|dated|interval|interval_unverifiable|cumulative|previous|transition), ``date``
    (resolved ISO or ``MM-DD`` when the model gave no year and no as-of exists)
    and ``window_days`` for interval mentions. Bounds and approximation labels
    belong to the captured number; exclusions apply before first-match dedupe.

    DAV-2373 additions: ``previous`` marks the opening value of
    「由A缩减至B」; ``bound_scope='magnitude'`` marks an absolute-magnitude
    bound; ``window_end_exclusive`` marks an N-day window that ends before the
    date stated in the following clause. Amounts owned by named non-target
    subjects (板块/行业/并列个股) are not extracted at all.
    DAV-2383 additions: ``transition`` marks the endpoint (current-period)
    value of 「由A缩减至B」, which is compared independently of any daily row.
    """
    if not isinstance(text, str) or not text.strip():
        return []
    text = _normalise_model_signs(text)
    mentions: list[dict[str, Any]] = []
    asof = _normalise_date_text(requested_as_of) if requested_as_of else None
    line_labels = _model_line_labels(text)
    table_scopes = _model_table_scopes(text)
    names = _model_security_names(text) if symbol else {}
    target_code, target_names = _model_target_identity(symbol, names)
    ranges = [(m.start(), m.end()) for m in _MODEL_AMOUNT_RANGE.finditer(text)]
    for field, match in _iter_model_amount_matches(text, line_labels, table_scopes):
        number_start = match.start(1)
        sent_start = max(
            (text.rfind(m, 0, number_start) for m in ("。", "；", ";", "\n")),
            default=-1,
        ) + 1
        sent_end = min(
            (pos for m in ("。", "；", ";", "\n") if (pos := text.find(m, match.end())) != -1),
            default=len(text),
        )
        clause_start, clause_end = _model_clause_bounds(text, number_start, match.end())
        line_start = text.rfind("\n", 0, number_start) + 1
        if line_start in table_scopes and not table_scopes[line_start]:
            continue
        table_scope = next((
            dict(scope) for scope in table_scopes.get(line_start, [])
            if scope["start"] <= number_start < scope["end"]
        ), None)
        header = table_scope["header"] if table_scope else ""
        if re.match(r"[* `]*(?:正向|负向)合计", header):
            # These cells only sum days of one sign.
            continue
        if table_scope:
            clause_start, clause_end = _model_table_fragment(
                text, table_scope, number_start, clause_start, clause_end,
            )
            table_scope["content"] = text[clause_start:clause_end]
            table_scope["prefix"] = text[table_scope["start"]:clause_start]
        clause = text[clause_start:clause_end]
        value_prefix = text[clause_start:number_start]
        earlier = table_scope["prefix"] if table_scope else text[sent_start:clause_start]
        suffix = re.split(r"[、|]", text[match.end():clause_end], maxsplit=1)[0]
        following_claim_paren = _model_following_claim_paren(text, match.end())
        if field == "netamount" and not symbol and table_scope and not table_scope["subject_bound"]:
            if following_claim_paren is not None:
                gross_text = text[following_claim_paren[0] + 1:following_claim_paren[1] - 1]
                if re.search(r"(?<!净)(?:流入|流出)", gross_text):
                    # An unbound table cell with only a gross inflow/outflow
                    # breakdown is not attributable to an analysed security.
                    continue
        netamount_scope = _model_mask_parentheticals(clause)
        if field == "netamount" and (
            "主力" in netamount_scope
            or table_scope and "主力" in table_scope["field_label"]
        ):
            continue
        if field == "r0_net":
            enclosing = _model_enclosing_paren_span(text, number_start)
            if enclosing:
                parenthetical = text[enclosing[0] + 1:enclosing[1]]
                if (
                    re.search(r"(?<!净)流入|(?<!净)流出", parenthetical)
                    and not re.search(r"净(?:额|流入|流出)", value_prefix)
                    and _model_has_own_amount(text[clause_start:enclosing[0]])
                ):
                    continue
        if any(marker in suffix for marker in _OUT_OF_SCOPE_MARKERS):
            continue
        if not symbol and any(marker in clause for marker in _OUT_OF_SCOPE_MARKERS):
            continue
        dated_trend_span = None if table_scope else _model_enclosing_paren_span(
            text, number_start,
        )
        dated_trend_item = _model_dated_trend_item_bounds(
            text, sent_start, number_start, dated_trend_span,
        )
        # A date's day and the following signed value can resemble a range.
        if not dated_trend_item and any(start <= number_start < end for start, end in ranges):
            continue
        if _model_other_source(value_prefix, earlier, header):
            continue
        if _MODEL_CONDITION_OPERATOR.search(value_prefix):
            continue
        if _MODEL_SUBWINDOW.search(value_prefix) and not _iter_model_date_ranges(value_prefix + suffix):
            continue
        if (
            suffix.startswith(("股", "手", "份", "笔"))
            or _MODEL_AUXILIARY_SUFFIX.match(suffix)
            or _MODEL_AUXILIARY_AMOUNT.search(value_prefix)
            or _MODEL_PRIOR_PERIOD_DELTA_PREFIX.search(value_prefix)
            or _MODEL_RATIO_ESTIMATE.search(value_prefix)
            or _MODEL_DENOMINATOR_TAIL.search(value_prefix)
            or re.search(r"均值|板块|行业|指数", header)
        ):
            continue
        magnitude_suffix = bool(_MODEL_MAGNITUDE_SUFFIX.match(suffix))
        if magnitude_suffix and _MODEL_MAGNITUDE_TRANSITION_END.search(value_prefix):
            continue
        gross_suffix = _MODEL_GROSS_SUFFIX.match(suffix)
        if gross_suffix and not _MODEL_YI_NUMBER.search(suffix[gross_suffix.end():]):
            continue
        if _model_is_conditional(
            clause, text[sent_start:clause_start],
            line_labels.get(line_start, ""), asof, table_scope,
        ):
            continue
        if table_scope:
            row_prefix = " ".join(filter(None, (
                table_scope["header"], table_scope["leading_labels"],
                table_scope["subject"], table_scope["field_label"],
            )))
            cell_prefix = text[table_scope["start"]:number_start]
            subject_prefix = " ".join(filter(None, (row_prefix, cell_prefix)))
            local_start = len(row_prefix) + (1 if row_prefix else 0)
            other_subject = _model_subject_is_other(
                subject_prefix, 0, local_start, len(subject_prefix), symbol, names,
            )
        else:
            other_subject = _model_subject_is_other(
                text, sent_start, clause_start, number_start, symbol, names,
            )
        if other_subject:
            continue
        if symbol and _model_amount_owner_is_other(
            clause, number_start - clause_start, target_code, target_names,
        ):
            continue
        # DAV-2469 P1: 板块/行业/并列主体持有的金额不是本标的读数。
        if symbol and _model_listed_amount_owner_is_other(
            text, number_start, target_code, target_names,
        ):
            continue
        if symbol and not table_scope and _model_bullet_amount_owner_is_other(
            text, line_start, number_start, line_labels.get(line_start, ""),
            target_code, target_names,
        ):
            continue
        if (
            field == "r0_net"
            and not _MODEL_OWN_NET_MARKER.search(value_prefix)
            and _model_other_field(value_prefix)
            and not _model_main_large_order_net_owns_amount(value_prefix)
        ):
            continue
        if (
            field == "r0_net"
            and _model_component_owns_amount(" ".join((header, value_prefix)))
            and not _model_main_large_order_net_owns_amount(value_prefix)
        ):
            continue
        matched_prefix = text[max(clause_start, match.start()):number_start]
        if header and not _MODEL_OWN_READING.search(matched_prefix):
            matched_prefix += " " + header
        if (
            dated_trend_item
            and dated_trend_span is not None
            and "流入" not in matched_prefix
            and "流出" not in matched_prefix
        ):
            # Later date/amount pairs share the direction of the list heading.
            lead = text[sent_start:dated_trend_span[0]]
            if "流入" not in lead:
                matched_prefix = lead
        num_str = match.group(1)
        value = _model_amount_value(match)
        if value is None:
            continue
        if (
            "流出" in matched_prefix
            and value > 0
            and not num_str.startswith(("+", "-"))
        ):
            value = -value

        kind = "daily"
        resolved_date: str | None = None
        window_days: int | None = None
        window_start: str | None = None
        scope_clause = clause
        # DAV-2388 #1/#2: 这条读数的「归属作用域」。
        # ① 金额后面紧跟的括号若自带另一笔金额，括号里的日期/窗口属于括号内
        #    那笔读数，不得倒灌回前一个已闭合的单日金额；
        # ② 「分别为 / 分别录得 / 依次为」与「日期（金额）、日期（金额）」这类
        #    逐日枚举项只共享行首标签，项内没有日期就无法定位归属日。
        bind_text = text
        claim_paren = following_claim_paren
        if claim_paren is not None:
            bind_text = (
                text[: claim_paren[0]]
                + " " * (claim_paren[1] - claim_paren[0])
                + text[claim_paren[1]:]
            )
        bind_sent_start, bind_sent_end = sent_start, sent_end
        bind_start, bind_end = clause_start, clause_end
        item_scope = None
        if dated_trend_item:
            item_scope = (*dated_trend_item, True)
        elif not table_scope:
            item_scope = _model_enumerated_item_bounds(
                text, sent_start, sent_end, number_start, match.end(),
            )
        if item_scope is not None:
            item_start, item_end, item_has_own_date = item_scope
            if not item_has_own_date:
                # 共用行首「N 日累计」/区间而没有归属日的枚举项：绑行首窗口或区间
                # 右端点都会把它变成假拒，故不作为独立读数提取。
                continue
            bind_sent_start, bind_sent_end = item_start, item_end
            bind_start, bind_end = item_start, item_end
            scope_clause = bind_text[bind_start:bind_end]
        # DAV-2469 P3c/P4b: 逐日序列与「从 A 递减至 B」共用的日期上下文。
        series_scope = None if table_scope or dated_trend_item else _model_series_scope(
            text, sent_start, sent_end, number_start, match.end()
        )
        chain_dates = {} if table_scope else _model_transition_chain_dates(
            text, sent_start, sent_end
        )
        chain_date = chain_dates.get(number_start)
        if number_start in chain_dates and chain_date is None:
            continue
        date_origin: str | None = None
        current_date = False
        if table_scope:
            scope_clause = " ".join(table_scope[key] for key in ("header", "field_label", "time", "content"))
            # DAV-2388 #1: 表格单元格里自带金额的括号是另一笔读数
            # （``-2.927957 亿元 (5日累计 -13.36亿)``），它的窗口不属于本格金额。
            scope_clause = _model_mask_amount_parens(scope_clause)
            # DAV-2469: 单元格里「(11-12 单日流出超 11 亿)」这类括号日期属于
            # 括号内另一笔读数，不能当成累计格自己的窗口末日。
            own_dates = _iter_model_dates(
                _model_mask_amount_parens(table_scope["content"])
            )
            if own_dates:
                preceding = [d for d in own_dates if clause_start + d[0] < number_start]
                date_ctx = (preceding or own_dates[:1])[-1][2:]
            else:
                bound_dates = _iter_model_dates(
                    " ".join((table_scope["field_label"], table_scope["time"], header))
                )
                date_ctx = bound_dates[-1][2:] if bound_dates else None
            if date_ctx is None and asof and _MODEL_CURRENT.search(table_scope["time"]):
                date_ctx = tuple(int(part) for part in asof.split("-"))
            date_origin = "table" if date_ctx is not None else None
            interval = _interval_context(scope_clause, 0, len(scope_clause), 0, len(scope_clause))
        else:
            date_result = _date_context(
                bind_text, bind_sent_start, bind_sent_end, bind_start, bind_end,
                number_start,
            )
            if date_result is None:
                lead = text[line_start:sent_start]
                lead_dates = _iter_model_dates(lead)
                bold_lead = re.fullmatch(r"\s*\*\*([^*\n]+。)", lead)
                lead_body = bold_lead.group(1).strip() if bold_lead else ""
                body_dates = _iter_model_dates(lead_body)
                current_sentence = text[sent_start:sent_end]
                starts_with_bold_current = bool(
                    re.match(
                        r"\s*\*\*\s*(?:[^。\n]*?)?当日",
                        text[sent_start:number_start],
                    )
                )
                if (
                    bold_lead
                    and text[sent_start:].startswith("**")
                    and len(lead_dates) == 1
                    and len(body_dates) == 1
                    and body_dates[0][0] == 0
                    and not _MODEL_ANY_YI_AMOUNT.search(lead)
                    and starts_with_bold_current
                ):
                    date_result = (*lead_dates[0][2:], "prefix")
            if date_result is None and _MODEL_PEAK_NOTE.match(text[match.end():]):
                lead = re.fullmatch(r"\s*\*\*([^*]+。)", text[line_start:sent_start])
                if lead and text[sent_start:].startswith("**"):
                    dates = _iter_model_dates(lead[1])
                    if len(dates) == 1:
                        date_result = (*dates[0][2:], "header")
            current_date = _model_fact_date_is_current(value_prefix, date_result)
            if current_date:
                date_ctx = None
            elif date_result is not None:
                date_ctx = date_result[:3]
                date_origin = date_result[3]
            else:
                date_ctx = None
            # The second value in a source contrast can share the one date
            # explicitly stated for the two readings in this sentence.
            if (
                date_ctx is None and _MODEL_OWN_SOURCE.search(value_prefix)
                and _MODEL_REFERENCE_SOURCE.search(earlier)
                and not current_date
                and not _MODEL_DIRECT_WINDOW.search(value_prefix)
            ):
                dates = _iter_model_dates(earlier)
                if len(dates) == 1:
                    date_ctx = dates[0][2:]
                    date_origin = "clause"
            interval = _interval_context(
                bind_text, bind_sent_start, bind_sent_end, bind_start, bind_end,
                number_start,
            )
            # DAV-2373 #5: 后面另一句里的趋势天数（「，连续3日呈现净流入」）
            # 不是这个已带日期金额的聚合窗口。
            if (
                interval
                and interval[2] == "suffix"
                and date_origin in {"clause", "header", "prefix"}
            ):
                interval = None
            # 非累计性小标题（「近两日的背离式流入：12-17 ... +0.6119 亿元」）
            # 只是概括随后逐日展开的主题；若冒号后的读数自带明确单日日期、
            # 且小标题本身未声明累计/合计/总计/窗口/聚合、也无起止日期区间，
            # 冒号后又未出现「截至/截止」，则按该单日读数核对。
            if (
                interval
                and interval[2] == "header"
                and date_origin in {"clause", "prefix"}
                and not _MODEL_CUMULATIVE.search(
                    bind_text[bind_sent_start:bind_start]
                )
            ):
                colon_pos = min(
                    (
                        pos
                        for mark in ("：", ":")
                        if (pos := bind_text.find(mark, bind_sent_start, bind_start)) != -1
                    ),
                    default=-1,
                )
                header_text = (
                    bind_text[bind_sent_start:colon_pos + 1]
                    if colon_pos >= 0
                    else ""
                )
                if (
                    header_text
                    and not re.search(r"累计|合计|总计|累加|共计|窗口|聚合", header_text)
                    and not _iter_model_date_ranges(header_text)
                    and not re.search(r"截至|截止", bind_text[colon_pos + 1:number_start])
                ):
                    interval = None
            # DAV-2469 P4a: 「创出近 5 个交易日单日净流出峰值」是回看极值，
            # 不是本金额的 5 日求和窗口。
            if (
                interval
                and interval[2] == "suffix"
                and _MODEL_LOOKBACK.search(bind_text[bind_end:bind_sent_end])
            ):
                interval = None
            # DAV-2469 P4a: 「5 日累计 -4.5418 亿元（受 11月03日-05日 大额
            # 净流出拖累）」的括号日期解释的是期内最大流出日，不是窗口末日。
            # 只有「截至/截止」才把后缀日期当作窗口端点。
            if (
                interval
                and date_origin == "suffix"
                and interval[2] in {"clause", "header", "prefix"}
                and not re.search(r"截至|截止", bind_text[bind_end:bind_sent_end])
            ):
                date_ctx = None
                date_origin = None
        if not table_scope:
            parenthesis = _model_enclosing_paren_span(text, number_start)
            if parenthesis and re.match(r"[ *_`]*(?:当前单日|今日单日|当日单日)", text[parenthesis[0] + 1:number_start]):
                bind_start, bind_end = parenthesis
                scope_clause = text[bind_start:bind_end]
                interval, date_ctx = None, None
                bind_sent_start, bind_sent_end = bind_start, bind_end
        window_scope = scope_clause if table_scope else bind_text[bind_sent_start:bind_end]
        # A window elsewhere in the sentence (or the duration of a
        # trend after the amount) is not the amount's aggregation
        # period. A local date/daily label wins unless a window still
        # directly modifies this amount. Keep explicit cumulative
        # headers and postfix totals, even when they include a date.
        amount_prefix = bind_text[bind_start:number_start]
        amount_suffix = bind_text[match.end():bind_end]
        if table_scope:
            amount_prefix = " ".join((
                header, table_scope["field_label"], table_scope["time"], value_prefix,
            ))
            amount_suffix = text[match.end():min(clause_end, table_scope["end"])]
        amount_inside_paren = bool(_model_enclosing_paren(text, number_start))
        date_ranges = [
            match for match in _iter_model_date_ranges(amount_prefix)
            if _date_range_scopes_amount(
                amount_prefix, match, len(amount_prefix),
                amount_inside_paren=amount_inside_paren,
            )
        ]
        single_dates = [
            d for d in _iter_model_dates(amount_prefix)
            if not any(r.start() <= d[0] < r.end() for r in date_ranges)
        ]
        daily_labels = list(_MODEL_DAILY_MARKER.finditer(amount_prefix))
        if interval and (single_dates or daily_labels):
            binding_start = max(
                single_dates[-1][1] if single_dates else 0,
                daily_labels[-1].end() if daily_labels else 0,
            )
            binding_prefix = amount_prefix[binding_start:]
            cumulative_header = amount_prefix[:binding_start]
            if (
                header and _MODEL_DIRECT_WINDOW.search(header)
                or _MODEL_CUMULATIVE.search(cumulative_header)
                and not re.search(r"后|此前|经历", cumulative_header)
            ):
                binding_prefix = amount_prefix
            direct_scope = binding_prefix + " " + (
                amount_suffix if _MODEL_CUMULATIVE.search(amount_suffix) else ""
            )
            interval = _interval_context(
                direct_scope, 0, len(direct_scope), 0, len(direct_scope),
                len(binding_prefix) + 1,
            )
            if interval:
                scope_clause = window_scope = direct_scope
        # DAV-2373 #6: 金额前自带「N日累计」标签时，这个 N 就是聚合窗口，
        # 句内趋势修饰语（「近两个交易日」）不得覆盖它。
        daily_transition = _MODEL_DAY_TRANSITION.search(amount_prefix)
        if daily_transition and _model_has_own_amount(amount_prefix[:daily_transition.start()]):
            interval = None
            amount_prefix = amount_prefix[daily_transition.start():]
        prior_total = _MODEL_PRIOR_TOTAL.search(amount_prefix)
        prior_total_before = amount_prefix[:prior_total.start()] if prior_total else ""
        prior_total_cutoff_anchor = bool(
            prior_total
            and not _MODEL_ANY_YI_AMOUNT.search(prior_total_before)
            and any(
                re.search(r"(?:截至|截止)(?:至|到)?\s*[*_\x60\s]*$", prior_total_before[:d[0]])
                for d in _iter_model_dates(prior_total_before)
            )
        )
        prior_total_has_anchor = bool(
            prior_total
            and (
                prior_total_cutoff_anchor
                or _iter_model_date_ranges(amount_prefix[prior_total.start():])
                or _iter_model_dates(amount_prefix[prior_total.start():])
            )
        )
        relative_part = _MODEL_RELATIVE_WINDOW_PART.match(amount_suffix.lstrip("元 *_`"))
        explicit_window = _model_explicit_window_days(amount_prefix)
        if prior_total and not explicit_window:
            explicit_window = _cn_int(prior_total[1])
        if table_scope and header.lstrip(" *").startswith("累计净额"):
            explicit_window = explicit_window or _model_explicit_window_days(
                line_labels.get(line_start, "")
            )
        if explicit_window:
            interval = ("interval", explicit_window, "explicit")
        own_window = bool(
            _MODEL_CUMULATIVE.search(scope_clause)
            or _MODEL_INTERVAL_BARE_DAYS.search(_mask_spans(
                scope_clause, [(d[0], d[1]) for d in _iter_model_dates(scope_clause)]
            ))
            or _iter_model_date_ranges(scope_clause)
        )
        # 表格单元格的日度标签位于同行其他列时仍属于这个值，
        # 但同一行的其他列不能用它们的趋势天数改写本格的窗口。
        daily_scope = scope_clause
        if table_scope:
            daily_scope = scope_clause + " " + str(table_scope.get("labels") or "")
        # DAV-2388 #2: 金额本身已带显式日期/区间端点时，端点就是窗口末日，
        # 后置的「…之后」不再是「窗口在下一事件前结束」的信号。
        claim_date_anchor = bool(date_ranges) or bool(single_dates)
        explicit_range = False
        if interval and (own_window or not _MODEL_DAILY_MARKER.search(daily_scope)):
            kind, window_days = interval[0], interval[1]
            # A historical N-day claim is anchored to its own window
            # end, not silently compared with the latest N records.
            if table_scope:
                scope_ranges = _iter_model_date_ranges(window_scope)
                date_range = scope_ranges[0] if scope_ranges else None
            elif date_ranges:
                # 金额所在子句自带的区间优先。
                date_range = date_ranges[-1]
            else:
                # DAV-2469 P4a: 同句多个窗口时，只取紧邻金额之前的那个。
                # DAV-2478: 本子句已自带日期/日窗口时，不得回退到前一句的区间。
                if _clause_has_own_date_token(amount_prefix):
                    date_range = None
                else:
                    date_range = _nearest_date_range(
                        window_scope, number_start - bind_sent_start,
                        amount_inside_paren=amount_inside_paren,
                    )
            if date_range is None and kind == "interval":
                postfix = re.match(r"(?:元)?[ *`]*[（(]([^）)]+)[）)]", amount_suffix)
                if postfix:
                    date_range = next((
                        item for item in _iter_model_date_ranges(postfix[1])
                        if item.group() == postfix[1].strip()
                    ), None)
            if date_range:
                month, day, end_month, end_day = date_range.groups()
                range_start = _resolve_model_date(
                    None, int(month), int(day), requested_as_of
                )
                range_end = _resolve_model_date(
                    None, int(end_month or month), int(end_day), requested_as_of
                )
                if (
                    range_start
                    and range_end
                    and len(range_start) == 10
                    and len(range_end) == 10
                    and range_start <= range_end
                ):
                    # DAV-2478 规则 1：显式起止日就是该金额的求和窗口，
                    # 不论句式写的是「合计」还是「累计」。
                    kind = "interval"
                    window_start = range_start
                    resolved_date = range_end
                    explicit_range = True
            elif date_ctx and kind == "interval":
                # A cumulative row can list each day's value after the
                # total. Its last date closes the window, unlike daily
                # mentions which bind to their nearest preceding date.
                dates = _iter_model_dates(scope_clause)
                window_date = dates[-1][2:] if dates else date_ctx
                resolved_date = _resolve_model_date(*window_date, requested_as_of)
        elif date_ctx is not None:
            year, month, day = date_ctx
            resolved_date = _resolve_model_date(
                year, month, day, requested_as_of
            )
            if resolved_date is None:
                kind = "interval_unverifiable"
            elif len(resolved_date) != 10:
                # Month-day only and no as-of anchor to resolve a year.
                kind = "dated"
            elif asof is None:
                # Bare extractor use without as-of context: keep the
                # historical behaviour (dated prose still counts as the
                # model's single-day claim); validate_model_summary
                # always passes as-of and gets true attribution.
                kind = "daily"
            elif resolved_date == asof:
                kind = "daily"
            else:
                kind = "dated"
        elif _MODEL_DAILY_MARKER.search(daily_scope):
            kind = "daily"
        elif table_scope:
            # DAV-2373 #5: 表格已建立局部作用域后，不再回退到整行扫描——
            # 同行邻列的趋势描述（「连续2日主动卖单占优」）不是本格的窗口。
            interval = _interval_context(scope_clause, 0, len(scope_clause), 0, len(scope_clause))
            if interval is None:
                kind = "daily"
            else:
                kind, window_days = interval[0], interval[1]
        else:
            interval = _interval_context(
                bind_text, bind_sent_start, bind_sent_end, bind_start, bind_end,
                number_start,
            )
            if interval is None:
                kind = "daily"
            else:
                kind, window_days = interval[0], interval[1]

        # DAV-2469 P4a: 后缀里的「创出近 N 日峰值」是回看极值，不是本金额的
        # 求和窗口；即使回退扫描重新命中，也退回单日口径。
        if (
            interval
            and interval[2] == "suffix"
            and _MODEL_LOOKBACK.search(bind_text[bind_end:bind_sent_end])
        ):
            kind = "daily"
            window_days = None
            window_start = None

        if _MODEL_PEAK_NOTE.match(amount_suffix) and not explicit_window:
            if date_ctx is not None:
                resolved_date = _resolve_model_date(*date_ctx, requested_as_of)
            if resolved_date:
                kind = "dated" if asof and resolved_date != asof else "daily"
            elif current_date or _MODEL_DAILY_MARKER.search(value_prefix):
                kind = "daily"
            else:
                kind = "interval_unverifiable"
            window_days = None
            window_start = None

        # A list of daily readings does not state a sum. The series rules
        # below bind its entries when the report gives a date range.
        trend_paren = _model_enclosing_paren_span(text, number_start)
        if interval and trend_paren:
            opening, closing = trend_paren
            trend_prefix = text[bind_start:opening]
            if (
                _MODEL_STREAK_PHRASE.search(trend_prefix)
                and re.search(r"衰减|递减|回落|净流入|净流出", trend_prefix)
                and not _MODEL_CUMULATIVE.search(trend_prefix)
                and sum(1 for _ in _MODEL_ANY_YI_AMOUNT.finditer(text, opening + 1, closing)) > 1
            ):
                kind = "interval_unverifiable"
                resolved_date = None
                window_days = None
                window_start = None

        # DAV-2469 P3c: 逐日序列项按项序绑定区间内交易日，首项不是区间合计。
        if series_scope:
            kind = "series"
            window_days = None
            window_start = None
            resolved_date = None
        # DAV-2386 #1: 「主力净额合计（超大单+大单代理口径）」里的「合计」是分单
        # 分量的合计口径（等于个股当日主力净额），不是多日累计窗口。父
        # f0dc92a0 能按当日值比对（mismatch/blocked）。若仍归为多日累计，
        # 单条记录时窗口不足会被改成弃权（unverifiable），那是把「能判定」
        # 降级为「判不了」，属于放宽失败方向。
        if (
            field == "r0_net"
            and kind == "cumulative"
            and _MODEL_OWN_NET_TOTAL.search(amount_prefix)
        ):
            kind = (
                "dated"
                if (resolved_date and asof and resolved_date != asof)
                else "daily"
            )
            window_days = None
            window_start = None

        bound_prefix = text[match.start():number_start]
        bound_suffix = bind_text[match.end():bind_end].lstrip("元")
        comparison = _model_bound(bound_prefix, bound_suffix)
        bound_scope = None
        if (
            comparison == "upper"
            and _MODEL_ABSOLUTE_MAGNITUDE.search(
                bind_text[bind_start:number_start] + " " + bound_suffix
            )
        ):
            bound_scope = "magnitude"
        # DAV-2373 #4: 「由 2.26 亿元缩减至 0.59 亿元」的开头值是期初值，
        # 不是当期值；它应对齐上一交易日，而不是写着当期日期的值。
        # DAV-2383 #2: 终点值 B 是当期读数，必须单独成为一条 mention 参与
        # 比对（kind="transition"），否则把 B 写错不会有任何校验。
        current_kind = kind
        endpoint: dict[str, Any] | None = None
        previous_window_days: int | None = None
        skip_magnitude_start = False
        if (
            _MODEL_PREVIOUS_VALUE_PREFIX.search(amount_prefix)
            and _MODEL_PREVIOUS_VALUE_SUFFIX.match(amount_suffix)
        ):
            endpoint_date = None
            endpoint_match = _MODEL_TRANSITION_ENDPOINT.match(amount_suffix)
            if chain_dates and endpoint_match is not None:
                endpoint_ctx = chain_dates.get(
                    match.end() + endpoint_match.start(1)
                )
                if endpoint_ctx is not None:
                    endpoint_date = _resolve_model_date(
                        *endpoint_ctx, requested_as_of
                    )
            endpoint = _model_transition_endpoint(
                bind_text, amount_suffix, match.end(), bind_start,
                field=field, kind=current_kind, resolved_date=resolved_date,
                endpoint_date=endpoint_date,
                window_days=window_days,
                window_start=window_start,
                explicit_cumulative=bool(explicit_window),
            )
            if magnitude_suffix:
                # 起点为「量级」估算时跳过起点本身；仅当终点也带「量级」
                # （如「由0.1亿元量级跳至0.8亿元量级」）时一并跳过终点，
                # 否则保留精确终点 mention 参与核验。
                skip_magnitude_start = True
                if (
                    endpoint is not None
                    and endpoint_match is not None
                    and _MODEL_MAGNITUDE_SUFFIX.match(
                        amount_suffix[endpoint_match.end():]
                    )
                ):
                    endpoint = None
            kind = "previous"
            # DAV-2478 规则 3：「N 日累计 … 从 X 回升/降至 Y」的 X 是同一个
            # N 日累计窗口去掉 as-of 当日后的合计，不是前一交易日的单日值。
            # 只有窗口写在金额前、且没有另有显式日期时才启用。
            if (
                interval
                and interval[0] == "interval"
                and interval[1]
                and _MODEL_CUMULATIVE.search(amount_prefix)
                and _MODEL_CUMULATIVE_REBOUND.search(amount_suffix[:12])
                and not date_ranges
                and not single_dates
            ):
                previous_window_days = int(interval[1])
            window_days = None
        elif _MODEL_PRIOR_PERIOD_PREFIX.search(amount_prefix):
            # DAV-2388 #2: 「较前一日的 -2.84 亿元」是上一交易日读数，不得按
            # 当日粒度比对（否则与当日 -0.1658 亿相撞变成假拒）。
            kind = "previous"
            window_days = None
            window_start = None
        # DAV-2469 P4b: 过渡链的日期来自前文同一组逐日序列，覆盖 previous 粒度。
        if chain_date is not None:
            chain_resolved = _resolve_model_date(*chain_date, requested_as_of)
            if chain_resolved:
                resolved_date = chain_resolved
                kind = "daily" if chain_resolved == asof else "dated"
                window_days = None
                window_start = None
        parent_window_days = None
        if relative_part and not explicit_range and kind in {
            "daily", "dated", "interval", "interval_unverifiable",
        }:
            parent_window = _MODEL_PARENT_WINDOW.search(amount_prefix)
            if parent_window:
                parent_window_days = _cn_int(parent_window[1])
                window_days = _cn_int(relative_part[2])
                kind = "interval"
        if not skip_magnitude_start:
            mentions.append(
                {
                    "field": field,
                    "value_text": _decimal_text(value) or "",
                    "value": value,
                    "kind": kind,
                    "date": resolved_date,
                    "window_days": window_days,
                    "window_start": window_start,
                    "comparison": comparison,
                    "bound_scope": bound_scope,
                    "prior_total": bool(prior_total and not prior_total_has_anchor),
                    "parent_window_days": parent_window_days,
                    "window_part": relative_part[1] if parent_window_days else None,
                    "explicit_daily": bool(
                        kind == "daily" and _MODEL_ASOF_MARKER.search(value_prefix)
                        and _MODEL_OWN_READING.search(value_prefix)
                    ),
                    "window_end_exclusive": bool(
                        kind == "interval" and (
                            not claim_date_anchor and (
                                _MODEL_TRANSITION_END.search(amount_suffix)
                                or _MODEL_PRIOR_STREAK.search(amount_prefix)
                            )
                            or prior_total and not prior_total_has_anchor and not explicit_range
                            and re.match(r"(?:元)?\s*转(?:为|成)\s*(?:当日|单日)", amount_suffix)
                        )
                    ),
                    "previous_window_days": previous_window_days,
                    "explicit_range": explicit_range,
                    "approximate": any(
                        word in bind_text[max(bind_start, number_start - 15):match.end() + 15]
                        for word in ("约", "大致", "大约", "左右", "接近", "达", "超")
                    ) or bool(re.search(
                        r"(?:近|约|大约|接近|不足|超过|超|逾)\s*[*_`\s]*$",
                        bind_text[bind_start:number_start],
                    )),
                    **(series_scope or {}),
                }
            )
        if endpoint is not None:
            mentions.append(endpoint)
    return mentions


def _model_transition_endpoint(
    text: str,
    amount_suffix: str,
    amount_end: int,
    clause_start: int,
    *,
    field: str,
    kind: str,
    resolved_date: str | None,
    endpoint_date: str | None = None,
    window_days: int | None = None,
    window_start: str | None = None,
    explicit_cumulative: bool = False,
) -> dict[str, Any] | None:
    """DAV-2383 #2 / DAV-2386 #3: build the current-period mention for 「由A…至B」's B.

    Daily/dated transitions bind B to the as-of / same-date reading. Interval and
    cumulative transitions no longer drop B (DAV-2386 裁定 3):

    * 「N 日累计…由 A 至 B」— B *is* the current N-day cumulative reading, so it is
      bound to the N-day window (uncomputable window ⇒ ``interval`` stays
      unverifiable instead of silently passing);
    * 「连续 N 个交易日…由 A 缩减至 B」— the window describes the streak, B is the
      latest daily reading, so B is compared at daily granularity;
    * 无 N 的「累计…由 A 至 B」— B is compared against the caller's cumulative window.

    Returns ``None`` only when the endpoint is not a parseable 亿 amount.
    """
    endpoint_match = _MODEL_TRANSITION_ENDPOINT.match(amount_suffix)
    if endpoint_match is None:
        return None
    value = _model_amount_value(endpoint_match)
    if value is None:
        return None
    if kind in {"daily", "dated"}:
        endpoint_kind, endpoint_window = "transition", None
    elif kind == "interval":
        if explicit_cumulative and window_days:
            endpoint_kind, endpoint_window = "interval", window_days
        else:
            endpoint_kind, endpoint_window = "transition", None
    elif kind == "cumulative":
        endpoint_kind, endpoint_window = "cumulative", window_days
    else:
        endpoint_kind, endpoint_window = "interval_unverifiable", None
    endpoint_start = amount_end + endpoint_match.start(1)
    endpoint_prefix = text[clause_start:endpoint_start]
    # Same sign rule as the main loop: a 流出 clause with an unsigned number is
    # a negative net amount.
    if (
        "流出" in endpoint_prefix
        and value > 0
        and not endpoint_match.group(1).startswith(("+", "-"))
    ):
        value = -value
    endpoint_suffix = amount_suffix[endpoint_match.end():]
    comparison = _model_bound(
        amount_suffix[:endpoint_match.start(1)], endpoint_suffix
    )
    bound_scope = None
    if (
        comparison == "upper"
        and _MODEL_ABSOLUTE_MAGNITUDE.search(endpoint_prefix + " " + endpoint_suffix)
    ):
        bound_scope = "magnitude"
    return {
        "field": field,
        "value_text": _decimal_text(value) or "",
        "value": value,
        "kind": endpoint_kind,
        "date": endpoint_date if endpoint_date is not None else resolved_date,
        "window_days": endpoint_window,
        "window_start": window_start if endpoint_kind == "interval" else None,
        "comparison": comparison,
        "bound_scope": bound_scope,
        "window_end_exclusive": False,
        # DAV-2386 #3: B is a separately asserted value; it must not be
        # collapsed into another mention of the same window by first-match-wins.
        "role": "transition_endpoint",
        "approximate": any(
            word in text[max(clause_start, endpoint_start - 15):min(len(text), endpoint_start + 15)]
            for word in ("约", "大致", "大约", "左右", "接近", "达", "超")
        ),
    }


def _structured_previous_date(
    records: Iterable[Mapping[str, Any]],
    field: str,
    source: str | None,
    before_date: str,
) -> str | None:
    """Latest structured record date strictly before ``before_date``."""
    dates: list[str] = []
    for record in records:
        if not isinstance(record, Mapping) or record.get("status") != "available":
            continue
        if source is not None and str(record.get("source") or "") != str(source):
            continue
        normalized, error = _normalise_summary_record(record, field=field)
        if normalized is None or error:
            continue
        record_date = str(normalized.get("date") or "")
        if len(record_date) == 10 and record_date < before_date:
            dates.append(record_date)
    return max(dates) if dates else None


def _structured_value_on_date(
    records: Iterable[Mapping[str, Any]],
    field: str,
    target_date: str,
    source: str | None,
) -> tuple[Decimal | None, str]:
    """Return the structured field value recorded on ``target_date``.

    ``target_date`` is either ``YYYY-MM-DD`` (full match) or ``MM-DD`` (matched
    by month-day suffix when the model gave no year). Multiple sources on the
    same date only compare when they agree; ambiguity stays unverifiable.
    """
    values: list[Decimal] = []
    for record in records:
        if not isinstance(record, Mapping) or record.get("status") != "available":
            continue
        if source is not None and str(record.get("source") or "") != str(source):
            continue
        normalized, error = _normalise_summary_record(record, field=field)
        if normalized is None or error:
            continue
        record_date = str(normalized.get("date") or "")
        if len(target_date) == 10:
            hit = record_date == target_date
        else:
            hit = record_date[5:] == target_date
        if not hit:
            continue
        value = decimal_value(normalized.get(field))
        if value is not None:
            values.append(value)
    unique = set(values)
    if len(unique) == 1:
        return values[0], "ok"
    if not unique:
        return None, "no_record_on_date"
    return None, "conflicting_records_on_date"


def _structured_dates_between(
    records: Iterable[Mapping[str, Any]],
    field: str,
    start: str,
    end: str,
    source: str | None,
) -> list[str]:
    """DAV-2469 P3c: 区间内该字段有结构化读数的交易日（升序、去重）。"""
    dates: set[str] = set()
    for record in records:
        if not isinstance(record, Mapping) or record.get("status") != "available":
            continue
        if source is not None and str(record.get("source") or "") != str(source):
            continue
        normalized, error = _normalise_summary_record(record, field=field)
        if normalized is None or error:
            continue
        record_date = str(normalized.get("date") or "")
        if len(record_date) == 10 and start <= record_date <= end:
            if decimal_value(normalized.get(field)) is not None:
                dates.add(record_date)
    return sorted(dates)


def _interval_summary_across_sources(
    records: list[Mapping[str, Any]],
    *,
    window: int,
    field: str | None,
    source: str | None,
    window_end: str,
) -> dict[str, Any]:
    """DAV-2386 #2: N 日窗口的核对值，选定源覆盖不了时回退到其他已记录源。

    报告由多源 evidence 生成：选定源可能只有 as-of 当日一条记录，而同一份
    evidence 里另一来源完整记录了这 N 个交易日（例如「近 5 日累计主力净额为
    +0.0493 亿元」对 eastmoney_individual_fund_flow 的 5 日序列）。逐源计算，
    只有各源结果完全一致时才采纳，多源数值分歧仍然弃权——只把「缺覆盖」
    从弃权变成可核，不把「不确定」换成「放行」。
    """
    primary = summarize_evidence(
        records, window_days=window, field=field, source=source,
        requested_as_of=window_end,
    )
    if primary.get("status") == "available" or source is None or not field:
        return primary
    candidates: list[tuple[Decimal, dict[str, Any]]] = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, Mapping):
            continue
        name = str(record.get("source") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        summary = summarize_evidence(
            records, window_days=window, field=field, source=name,
            requested_as_of=window_end,
        )
        if summary.get("status") != "available":
            continue
        value = decimal_value(summary.get(field))
        if value is None:
            continue
        candidates.append((value, summary))
    if not candidates or len({value for value, _summary in candidates}) != 1:
        return primary
    return candidates[0][1]


def _structured_range_sum(
    records: Iterable[Mapping[str, Any]],
    field: str,
    start: str,
    end: str,
    source: str | None,
) -> dict[str, Any]:
    """DAV-2478 规则 1: 显式起止日区间的逐日合计。

    ``dates`` 只取结构化 records 自带的日期（交易日），不按自然日展开；区间内
    任一天没有该字段记录时会进入 ``missing``，调用方必须继续拦截，不能把
    「缺记录」当成「区间更短」而静默放行。
    """
    calendar: set[str] = set()
    for record in records:
        if not isinstance(record, Mapping) or record.get("status") != "available":
            continue
        record_date = _date_value(record)
        if record_date and len(record_date) == 10 and start <= record_date <= end:
            calendar.add(record_date)
    dates = sorted(calendar)
    values: list[Decimal] = []
    missing: list[str] = []
    for record_date in dates:
        value, _why = _structured_value_on_date(records, field, record_date, source)
        if value is None and source is not None:
            value, _why = _structured_value_on_date(records, field, record_date, None)
        if value is None:
            missing.append(record_date)
        else:
            values.append(value)
    return {
        "dates": dates,
        "missing": missing,
        "value": None if missing else sum(values, Decimal("0")),
    }


def _structured_window_without_asof(
    records: list[Mapping[str, Any]],
    field: str,
    window: int,
    asof: str,
    source: str | None,
) -> dict[str, Any] | None:
    """DAV-2478 规则 3: N 日累计窗口去掉 as-of 当日后的合计。

    返回 ``None`` 当窗口覆盖不足或任一日缺记录——调用方退回原有比对，不把
    不确定窗口降级成 ``unverifiable`` 放行。
    """
    summary = _interval_summary_across_sources(
        records, window=window, field=field, source=source, window_end=asof,
    )
    if summary.get("status") != "available":
        return None
    dates = [str(date) for date in (summary.get("dates") or [])]
    if len(dates) != window or asof not in dates:
        return None
    prior_dates = [date for date in dates if date != asof]
    values: list[Decimal] = []
    for record_date in prior_dates:
        value, _why = _structured_value_on_date(records, field, record_date, source)
        if value is None and source is not None:
            value, _why = _structured_value_on_date(records, field, record_date, None)
        if value is None:
            return None
        values.append(value)
    return {
        "value": sum(values, Decimal("0")),
        "dates": prior_dates,
        "window_days": window - 1,
    }


def extract_model_totals(
    text: str | None,
    *,
    requested_as_of: str | None = None,
    symbol: str | None = None,
) -> dict[str, str]:
    """Extract cumulative claims using the same attribution as daily claims."""
    found: dict[str, str] = {}
    for mention in _extract_model_mentions(text, requested_as_of=requested_as_of, symbol=symbol):
        if mention["kind"] in {"cumulative", "interval"}:
            found.setdefault(mention["field"], mention["value_text"])
    return found


def extract_model_daily_values(
    text: str | None,
    *,
    requested_as_of: str | None = None,
    symbol: str | None = None,
) -> dict[str, str]:
    """Extract daily (single-day) 亿元 values from model text.

    DAV-1291 F1: when ``requested_as_of`` is provided, values carrying an
    explicit date that differs from the as-of day are attributed to their own
    date and are NOT returned here (they are compared against that date's
    structured record inside :func:`validate_model_summary` instead).
    """
    found: dict[str, str] = {}
    for mention in _extract_model_mentions(text, requested_as_of=requested_as_of, symbol=symbol):
        if mention["kind"] != "daily":
            continue
        field = mention["field"]
        if field not in found:
            found[field] = mention["value_text"]
    return found


def validate_model_summary(
    records: Iterable[Mapping[str, Any]],
    model_text: str | None,
    *,
    window_days: int = DEFAULT_WINDOW_DAYS,
    tolerance: Decimal = Decimal("0.01"),
    selected_field: str | None = None,
    selected_source: str | None = None,
    requested_as_of: str | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    """Mark model totals and daily values against structured evidence."""
    # Materialize once: dated/interval attribution re-iterates the records.
    records = list(records)
    # DAV-2469: 调用方的选择窗口与实际比较窗口可能不同（如选择 1 日、累计
    # 语义按 5 日比较）；两者都写入结果，避免把 window_days 混标成同一口径。
    comparison_window_days = (
        window_days if window_days > 1 else DEFAULT_WINDOW_DAYS
    )
    structured_cum = summarize_evidence(
        records,
        window_days=comparison_window_days,
        field=selected_field,
        source=selected_source,
        requested_as_of=requested_as_of,
    )
    structured_daily = summarize_evidence(
        records,
        window_days=1,
        field=selected_field,
        source=selected_source,
        requested_as_of=requested_as_of,
    )

    model_totals = extract_model_totals(
        model_text, requested_as_of=requested_as_of, symbol=symbol
    )
    model_daily = extract_model_daily_values(
        model_text, requested_as_of=requested_as_of, symbol=symbol
    )
    mentions = _extract_model_mentions(model_text, requested_as_of=requested_as_of, symbol=symbol)

    mismatches: list[dict[str, str]] = []
    unverifiable: list[str] = []
    matched_fields: list[str] = []
    interval_summary_cache: dict[tuple[int, str | None], dict[str, Any]] = {}

    def _note_unverifiable(model_field: str) -> None:
        if model_field not in unverifiable:
            unverifiable.append(model_field)

    def _compare_mention(
        mention: Mapping[str, Any],
        structured_value: Decimal | None,
        scope: dict[str, Any],
        reason: str,
    ) -> None:
        model_field = str(mention["field"])
        model_value = mention.get("value")
        if structured_value is None or not isinstance(model_value, Decimal):
            if structured_value is None:
                _note_unverifiable(model_field)
            return
        if not _model_value_matches(mention, structured_value, tolerance):
            mismatch = {
                "field": model_field,
                "structured": _decimal_text(structured_value) or "",
                "model": _decimal_text(model_value) or "",
                "unit": "亿元",
                "reason": reason,
            }
            mismatch.update(scope)
            if mention.get("comparison"):
                mismatch["comparison"] = mention["comparison"]
            elif mention.get("approximate"):
                # Keep the existing rhetorical-warning thresholds; attribute
                # approximation to this mention, not an earlier equal substring.
                mismatch["approximate"] = True
            mismatches.append(mismatch)
        else:
            matched_fields.append(model_field)

    seen_scopes: set[tuple[Any, ...]] = set()
    seen_values: set[tuple[Any, ...]] = set()
    # DAV-2383 #2: the 「由A至B」 endpoint is a same-day reading but must not be
    # collapsed into the daily row's first-match-wins slot: both values are
    # asserted by the report, so either one being wrong has to surface.
    # DAV-2386 #3: the same applies when the endpoint carries a window
    # (「N 日累计…由 A 至 B」), hence ``role`` joins the dedupe key.
    asof = _normalise_date_text(requested_as_of) if requested_as_of else None
    for mention in mentions:
        model_field = str(mention["field"])
        kind = str(mention["kind"])
        # Any compared reading occupies its scope. Only a distinct explicit
        # current-day assertion can add a comparison to an occupied scope.
        dedupe_key = (
            model_field,
            kind,
            mention.get("date") if kind in {"dated", "interval", "previous", "transition"} else None,
            mention.get("window_days") if kind == "interval" else None,
            mention.get("window_start") if kind == "interval" else None,
            bool(mention.get("window_end_exclusive") or mention.get("prior_total")) if kind == "interval" else None,
            mention.get("parent_window_days") if kind == "interval" else None,
            mention.get("window_part") if kind == "interval" else None,
            mention.get("role"),
            mention.get("series_index") if kind == "series" else None,
            mention.get("series_start") if kind == "series" else None,
            mention.get("series_end") if kind == "series" else None,
        )
        value_key = (dedupe_key, mention.get("value"))
        if dedupe_key in seen_scopes and (
            not mention.get("explicit_daily") or value_key in seen_values
        ):
            continue
        seen_scopes.add(dedupe_key)
        seen_values.add(value_key)

        if kind == "daily":
            _compare_mention(
                mention,
                decimal_value(structured_daily.get(model_field)),
                {
                    "kind": "daily",
                    "as_of": structured_daily.get("as_of"),
                    "selected_window_days": window_days,
                    "comparison_window_days": 1,
                },
                "model daily value differs from structured evidence",
            )
        elif kind == "dated":
            target_date = str(mention.get("date") or "")
            structured_value, _why = _structured_value_on_date(
                records, model_field, target_date, selected_source
            )
            if structured_value is None and selected_source is not None:
                # DAV-2386 #2: 选定源没有该日期记录时，用同一份 evidence 里
                # 其他来源的同一字段核对（多源不一致仍弃权）。
                structured_value, _why = _structured_value_on_date(
                    records, model_field, target_date, None
                )
            _compare_mention(
                mention,
                structured_value,
                {
                    "kind": "dated",
                    "date": target_date,
                    "selected_window_days": window_days,
                    "comparison_window_days": 1,
                },
                "model dated value differs from structured evidence of the same date",
            )
        elif kind == "previous":
            # DAV-2373 #4: 「由A缩减至B」的 A 是上一交易日读数，B 才是当期值。
            # 仍然校 A，只是对齐到上一交易日，不把它当成当期值。
            anchor = str(mention.get("date") or requested_as_of or "")
            previous_window = int(mention.get("previous_window_days") or 0)
            if previous_window > 1 and anchor:
                window_value = _structured_window_without_asof(
                    records, model_field, previous_window,
                    _normalise_date_text(anchor) or anchor, selected_source,
                )
                if window_value is not None:
                    _compare_mention(
                        mention,
                        window_value["value"],
                        {
                            "kind": "previous",
                            "date": window_value["dates"][-1] if window_value["dates"] else anchor,
                            "anchor": anchor,
                            "window_days": window_value["window_days"],
                            "window_start": window_value["dates"][0] if window_value["dates"] else None,
                            "selected_window_days": window_days,
                            "comparison_window_days": previous_window,
                        },
                        "model cumulative previous value differs from structured evidence of the same window excluding the as-of day",
                    )
                    continue
            previous_date = _structured_previous_date(
                records, model_field, selected_source, anchor
            ) if anchor else None
            if previous_date is None and anchor and selected_source is not None:
                previous_date = _structured_previous_date(
                    records, model_field, None, anchor
                )
            if previous_date is None:
                _note_unverifiable(model_field)
                continue
            previous_value, _why = _structured_value_on_date(
                records, model_field, previous_date, selected_source
            )
            if previous_value is None and selected_source is not None:
                previous_value, _why = _structured_value_on_date(
                    records, model_field, previous_date, None
                )
            _compare_mention(
                mention,
                previous_value,
                {
                    "kind": "previous",
                    "date": previous_date,
                    "anchor": anchor,
                    "selected_window_days": window_days,
                    "comparison_window_days": 1,
                },
                "model previous-period value differs from structured evidence of the prior trading day",
            )
        elif kind == "transition":
            # DAV-2383 #2: 「由A缩减至B」的 B 是当期值。独立比对：过渡句写错数字
            # （B=9.99 / -9.99）也必须拦截，不得靠日度行抵消。
            target_date = str(mention.get("date") or "")
            if target_date and asof and target_date != asof:
                structured_value, _why = _structured_value_on_date(
                    records, model_field, target_date, selected_source
                )
                if structured_value is None and selected_source is not None:
                    structured_value, _why = _structured_value_on_date(
                        records, model_field, target_date, None
                    )
                _compare_mention(
                    mention,
                    structured_value,
                    {
                        "kind": "dated",
                        "date": target_date,
                        "selected_window_days": window_days,
                        "comparison_window_days": 1,
                    },
                    "model transition endpoint value differs from structured evidence of the same date",
                )
            else:
                _compare_mention(
                    mention,
                    decimal_value(structured_daily.get(model_field)),
                    {
                        "kind": "daily",
                        "as_of": structured_daily.get("as_of"),
                        "selected_window_days": window_days,
                        "comparison_window_days": 1,
                    },
                    "model transition endpoint value differs from structured evidence",
                )
        elif kind == "series":
            # DAV-2469 P3c: 逐日序列项按项序对齐区间内的交易日；区间内的交易日
            # 数量与模型列出的项数不一致时，归属不唯一 → unverifiable。
            start_ctx = mention.get("series_start")
            end_ctx = mention.get("series_end")
            index = int(mention.get("series_index") or 0)
            count = int(mention.get("series_count") or 0)
            start = _resolve_model_date(*start_ctx, requested_as_of) if start_ctx else None
            end = _resolve_model_date(*end_ctx, requested_as_of) if end_ctx else None
            if not start or not end or count <= 0 or index < 0 or index >= count:
                _note_unverifiable(model_field)
                continue
            dates = _structured_dates_between(
                records, model_field, start, end, selected_source
            )
            if len(dates) != count and selected_source is not None:
                dates = _structured_dates_between(
                    records, model_field, start, end, None
                )
            if len(dates) != count:
                _note_unverifiable(model_field)
                continue
            target_date = dates[index]
            structured_value, _why = _structured_value_on_date(
                records, model_field, target_date, selected_source
            )
            if structured_value is None and selected_source is not None:
                structured_value, _why = _structured_value_on_date(
                    records, model_field, target_date, None
                )
            _compare_mention(
                mention,
                structured_value,
                {
                    "kind": "dated",
                    "date": target_date,
                    "series_index": index,
                    "series_count": count,
                    "selected_window_days": window_days,
                    "comparison_window_days": 1,
                },
                "model series item differs from structured evidence of the same date",
            )
        elif kind == "interval":
            window = int(mention.get("window_days") or 0)
            if mention.get("explicit_range"):
                # DAV-2478 规则 1：显式起止日按该区间逐日合计比对；区间内
                # 任一天缺记录或与声明的交易日数不符时继续拦截，不改判
                # unverifiable 放行。
                selected_canonical = (
                    _canonical_field(selected_field) if selected_field else None
                )
                if (
                    selected_canonical
                    and _canonical_field(model_field) != selected_canonical
                ):
                    _note_unverifiable(model_field)
                    continue
                range_start = str(mention.get("window_start") or "")
                range_end = str(mention.get("date") or "")
                model_value = mention.get("value")
                if not range_start or not range_end or not isinstance(model_value, Decimal):
                    _note_unverifiable(model_field)
                    continue
                range_result = _structured_range_sum(
                    records, model_field, range_start, range_end, selected_source,
                )
                range_dates = list(range_result["dates"])
                if not range_dates and window <= 0:
                    # 没有声明 N 日、区间内也没有任何交易日读数：无法确认这是
                    # 资金窗口（可能只是并列日期），沿用原有 unverifiable。
                    _note_unverifiable(model_field)
                    continue
                incomplete = (
                    bool(range_result["missing"])
                    or not range_dates
                    or (window > 0 and len(range_dates) != window)
                )
                if incomplete:
                    mismatches.append({
                        "field": model_field,
                        "structured": "",
                        "model": _decimal_text(model_value) or "",
                        "unit": "亿元",
                        "reason": (
                            "model interval claim cannot be summed against structured "
                            "evidence: explicit window is missing trading-day records"
                        ),
                        "kind": "interval",
                        "window_days": window or len(range_dates),
                        "window_start": range_start,
                        "window_end": range_end,
                        "missing_dates": range_result["missing"],
                        "selected_window_days": window_days,
                        "comparison_window_days": window or len(range_dates),
                    })
                    continue
                _compare_mention(
                    mention,
                    range_result["value"],
                    {
                        "kind": "interval",
                        "window_days": window or len(range_dates),
                        "window_start": range_start,
                        "window_end": range_end,
                        "selected_window_days": window_days,
                        "comparison_window_days": window or len(range_dates),
                    },
                    "model interval value differs from structured evidence of the same window",
                )
                continue
            if window <= 0:
                _note_unverifiable(model_field)
                continue
            window_end = str(mention.get("date") or requested_as_of or "")
            if mention.get("parent_window_days") and window_end:
                parent = _interval_summary_across_sources(
                    records, window=mention["parent_window_days"], field=model_field,
                    source=selected_source, window_end=window_end,
                )
                dates = parent.get("dates") or []
                parent_window_days = int(mention["parent_window_days"])
                if (
                    parent.get("status") != "available"
                    or len(dates) != parent_window_days
                    or window > parent_window_days
                ):
                    _note_unverifiable(model_field)
                    continue
                part = dates[:window] if mention.get("window_part") == "前" else dates[-window:]
                part_result = _structured_range_sum(
                    records, model_field, part[0], part[-1], selected_source,
                )
                if part_result.get("missing"):
                    _note_unverifiable(model_field)
                    continue
                _compare_mention(
                    mention,
                    part_result["value"],
                    {
                        "kind": "interval", "window_days": window,
                        "window_start": part[0], "window_end": part[-1],
                        "selected_window_days": window_days,
                        "comparison_window_days": window,
                    },
                    "model interval value differs from structured evidence of the same window",
                )
                continue
            if mention.get("window_end_exclusive"):
                # DAV-2373 #3: 「…连续4日净流出超1.43亿元后，11月2日转为流入」
                # 的窗口在 11-02 之前结束，不能把 11-02 当作窗口末日。
                window_end = _structured_previous_date(
                    records, model_field, selected_source, window_end
                ) or ""
                if not window_end:
                    _note_unverifiable(model_field)
                    continue
            elif mention.get("prior_total") and window_end:
                prior_end = _structured_previous_date(records, model_field, selected_source, window_end)
                if prior_end:
                    prior = _interval_summary_across_sources(
                        records, window=window, field=selected_field,
                        source=selected_source, window_end=prior_end,
                    )
                    if prior.get("status") == "available":
                        window_end = prior_end
            cache_key = (window, window_end)
            interval_summary = interval_summary_cache.get(cache_key)
            if interval_summary is None:
                interval_summary = _interval_summary_across_sources(
                    records,
                    window=window,
                    field=selected_field,
                    source=selected_source,
                    window_end=window_end,
                )
                interval_summary_cache[cache_key] = interval_summary
            # DAV-1291 F2: only compare when the structured evidence actually
            # covers the exact same N-day window; otherwise unverifiable.
            window_start = mention.get("window_start")
            if interval_summary.get("status") != "available" or (
                window_start and any(date < window_start for date in interval_summary.get("dates", []))
            ):
                _note_unverifiable(model_field)
                continue
            _compare_mention(
                mention,
                decimal_value(interval_summary.get(model_field)),
                {
                    "kind": "interval",
                    "window_days": window,
                    "window_start": (interval_summary.get("dates") or [None])[0],
                    "window_end": window_end,
                    "selected_window_days": window_days,
                    "comparison_window_days": window,
                },
                "model interval value differs from structured evidence of the same window",
            )
        elif kind == "cumulative":
            # DAV-1104: When window_days == 1 and structured_cum only has 1
            # record, structured evidence does not provide multi-day cumulative
            # data; a multi-day narrative cannot be compared against a
            # single-day record as if 1-day were the N-day sum.
            if window_days == 1 and (structured_cum.get("record_count") or 0) <= 1:
                _note_unverifiable(model_field)
                continue
            _compare_mention(
                mention,
                decimal_value(structured_cum.get(model_field)),
                {
                    "kind": "cumulative",
                    "window_days": comparison_window_days,
                    "selected_window_days": window_days,
                    "comparison_window_days": comparison_window_days,
                },
                "model cumulative total differs from structured evidence",
            )
        else:  # interval_unverifiable: 近一月/本周/以来/区间 等无精确窗口
            _note_unverifiable(model_field)

    model_dated: dict[str, str] = {}
    model_interval: dict[str, str] = {}
    for mention in mentions:
        field_name = str(mention["field"])
        if mention["kind"] == "dated" and field_name not in model_dated:
            model_dated[field_name] = mention["value_text"]
        if mention["kind"] == "interval" and field_name not in model_interval:
            model_interval[field_name] = mention["value_text"]

    combined_model = {
        **model_daily,
        **model_totals,
        **model_dated,
        **model_interval,
    }
    primary_structured = structured_daily if window_days == 1 else structured_cum

    # DAV-1104: Distinguish directional contradiction or exact assertion mismatch
    # (-> hard mismatch/blocked) from pure rhetorical/approximate deviation (-> validation_warning).
    hard_mismatches: list[dict[str, str]] = []
    rhetorical_warnings: list[dict[str, str]] = []
    directional_contradiction = False
    for m in mismatches:
        s_val = decimal_value(m.get("structured"))
        m_val = decimal_value(m.get("model"))
        if s_val is not None and m_val is not None:
            if (s_val > Decimal("0.02") and m_val < Decimal("-0.02")) or (
                s_val < Decimal("-0.02") and m_val > Decimal("0.02")
            ):
                directional_contradiction = True
        raw_model_str = m.get("model") or ""
        is_approx = False
        if model_text:
            search_str = raw_model_str.lstrip("+-")
            pos = model_text.find(search_str) if search_str else -1
            if pos != -1:
                ctx_start = max(0, pos - 15)
                ctx_end = min(len(model_text), pos + len(search_str) + 15)
                ctx = model_text[ctx_start:ctx_end]
                is_approx = not m.get("comparison") and (m.get("approximate", False) or any(w in ctx for w in ("约", "大致", "大约", "左右", "预估", "预计", "接近", "达", "超")))
        if s_val is not None and m_val is not None and s_val * m_val > 0 and is_approx:
            rel_diff = abs(s_val - m_val) / max(abs(s_val), Decimal("0.01"))
            if rel_diff <= Decimal("0.25") or abs(s_val - m_val) <= Decimal("0.10"):
                rhetorical_warnings.append(m)
                continue
        hard_mismatches.append(m)

    if primary_structured.get("status") == "data_conflict":
        status = "blocked"
    elif directional_contradiction or hard_mismatches:
        status = "mismatch"
    elif rhetorical_warnings:
        status = "validation_warning"
    elif selected_field:
        canonical_selected = _canonical_field(selected_field) or str(selected_field)
        if canonical_selected in (model_daily.keys() | model_totals.keys()):
            if canonical_selected in unverifiable or primary_structured.get("status") == "partial":
                status = "validation_warning"
            else:
                status = "matched"
        elif matched_fields:
            status = "validation_warning" if primary_structured.get("status") == "partial" else "matched"
        else:
            status = "not_checked"
    elif matched_fields:
        status = "validation_warning" if primary_structured.get("status") == "partial" else "matched"
    elif combined_model and (primary_structured.get("status") == "partial" or unverifiable):
        status = "validation_warning"
    elif combined_model:
        status = "matched"
    else:
        status = "not_checked"

    # DAV-2469 P5: 只有序列项且归属不唯一时，模型确实有读数但无法核对，
    # 应报 unverifiable（中性提示），而不是 not_checked。
    if status == "not_checked" and unverifiable:
        status = "unverifiable"

    # DAV-1291 rework: ``validation_warning`` is reserved for actual
    # within-tolerance rhetorical deviations. When nothing deviated and the
    # warning only reflects unverifiable mentions / partial structured windows,
    # report ``unverifiable`` so downstream copy does not falsely claim a
    # discrepancy. Both statuses stay non-blocking.
    if status == "validation_warning" and not rhetorical_warnings:
        status = "unverifiable"

    return {
        "status": status,
        "hard_guard": {
            "blocked": status in {"blocked", "mismatch"},
            "reason": "模型数值（单日或累计）与结构化 evidence 不一致或结构化窗口不可用"
            if status in {"blocked", "mismatch"}
            else (
                "模型数值表述与结构化基准存在局部偏差，降级为警示"
                if status == "validation_warning"
                else (
                    "部分模型数值无法与结构化数据核对（缺对应日期或窗口），未作偏差判定"
                    if status == "unverifiable"
                    else "no explicit model total"
                )
            ),
        },
        "structured": primary_structured,
        "selected_field": selected_field,
        "selected_source": selected_source,
        "selected_window_days": window_days,
        "comparison_window_days": comparison_window_days,
        "requested_as_of": requested_as_of,
        "model": combined_model,
        "model_totals": model_totals,
        "model_daily": model_daily,
        "model_dated": model_dated,
        "model_interval": model_interval,
        "unverifiable_fields": unverifiable,
        "mismatches": mismatches,
        "tolerance": _decimal_text(tolerance),
    }


# ---------------------------------------------------------------------------
# Scale metrics normalization (D-03-1 / C-09-3)
# Pure arithmetic: net_to_circ_mv, net_to_amount
# ---------------------------------------------------------------------------


class DecimalRatio(Decimal):
    """Decimal representing a scale ratio with seamless float/approx comparisons."""

    def __hash__(self) -> int:
        return super().__hash__()

    def __sub__(self, other: Any) -> Any:
        if isinstance(other, float):
            return float(self) - other
        return super().__sub__(other)

    def __rsub__(self, other: Any) -> Any:
        if isinstance(other, float):
            return other - float(self)
        return super().__rsub__(other)

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, float):
            return float(self) == other
        return super().__eq__(other)

    def __lt__(self, other: Any) -> bool:
        if isinstance(other, float):
            return float(self) < other
        return super().__lt__(other)

    def __le__(self, other: Any) -> bool:
        if isinstance(other, float):
            return float(self) <= other
        return super().__le__(other)

    def __gt__(self, other: Any) -> bool:
        if isinstance(other, float):
            return float(self) > other
        return super().__gt__(other)

    def __ge__(self, other: Any) -> bool:
        if isinstance(other, float):
            return float(self) >= other
        return super().__ge__(other)


SCALE_METRIC_VALID_UNITS: dict[str, Decimal] = {
    "元": Decimal("1"),
    "rmb": Decimal("1"),
    "cny": Decimal("1"),
    "yuan": Decimal("1"),
    "万": Decimal("10000"),
    "万元": Decimal("10000"),
    "亿": Decimal("100000000"),
    "亿元": Decimal("100000000"),
}


def _normalize_scale_metric_unit(unit: Any) -> tuple[Decimal | None, str | None]:
    """Validate unit against explicit scale metric conversion table (万元/亿元/元).

    Returns:
        (multiplier_to_yuan, canonical_unit_name) or (None, None) if invalid/unsupported.
    """
    if unit is None:
        return None, None
    text = str(unit).strip().lower()
    if not text:
        return None, None
    multiplier = SCALE_METRIC_VALID_UNITS.get(text)
    if multiplier is None:
        return None, None
    if text in {"元", "rmb", "cny", "yuan"}:
        canonical = "元"
    elif text in {"万", "万元"}:
        canonical = "万元"
    elif text in {"亿", "亿元"}:
        canonical = "亿元"
    else:
        canonical = text
    return multiplier, canonical


def _normalize_symbol_code(symbol: Any) -> str | None:
    """Normalize A-share stock code/symbol to standard 6-digit or 6-digit.MARKET format."""
    if symbol is None:
        return None
    text = str(symbol).strip().upper()
    if not text:
        return None
    match = re.search(r"(\d{6})", text)
    if not match:
        return text
    code = match.group(1)
    if text.endswith((".SH", ".SZ", ".BJ")):
        return f"{code}.{text[-2:]}"
    if text.startswith(("SH", "SZ", "BJ")):
        return f"{code}.{text[:2]}"
    market = (
        "SH"
        if code.startswith(("5", "6", "9"))
        else "BJ"
        if code.startswith(("4", "8"))
        else "SZ"
    )
    return f"{code}.{market}"


def _to_yuan_decimal(
    value: Any, unit: Any, field_name: str
) -> tuple[Decimal | None, str | None, str | None]:
    """Convert an amount to exact Decimal in 元.

    Returns:
        (amount_in_yuan, canonical_unit, gap_error)
    """
    if value is None:
        return None, None, f"{field_name}缺失"
    dec_val = decimal_value(value)
    if dec_val is None:
        return None, None, f"{field_name} ({value!r}) 无法解析为有效有限数值"
    if unit is None or not str(unit).strip():
        return None, None, f"{field_name}单位缺失，不得默认单位"
    multiplier, canonical_unit = _normalize_scale_metric_unit(unit)
    if multiplier is None:
        return (
            None,
            None,
            f"{field_name}单位 '{unit}' 无效或不支持（仅允许显式换算表：万元/亿元/元）",
        )
    try:
        yuan_val = dec_val * multiplier
    except (DecimalException, OverflowError, ValueError) as exc:
        return None, None, f"{field_name} 换算溢出或异常: {exc}"
    if not yuan_val.is_finite():
        return None, None, f"{field_name} 换算后非有限数值"
    return yuan_val, canonical_unit, None


def calculate_fund_flow_scale_metrics(
    ts_code: Any = None,
    trade_date: Any = None,
    net_amount: Any = None,
    net_amount_unit: Any = None,
    circ_mv: Any = None,
    circ_mv_unit: Any = None,
    amount: Any = None,
    amount_unit: Any = None,
    *,
    circ_mv_source: Any = None,
    circ_mv_trade_date: Any = None,
    circ_mv_ts_code: Any = None,
    amount_source: Any = None,
    amount_trade_date: Any = None,
    amount_ts_code: Any = None,
    denominator_source: Any = None,
    denominators: Mapping[str, Any] | None = None,
    daily_basic: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Pure function calculating fund flow scale metrics: net_to_circ_mv and net_to_amount.

    Contracts:
    1. Input: at least ts_code, trade_date, net_amount+unit, denominator (circ_mv and/or amount)+unit.
       Must be same-day and same-security.
    2. Convert to same currency unit before division. Reject invalid units (explicit table: 万元/亿元/元).
       No float default to 0.
    3. Denominator <= 0 rejected with gap recorded. Absolute net amount preserved. Missing market cap
       allows turnover ratio only; the two metrics never substitute for each other.
    4. Outputs named fields net_to_circ_mv, net_to_amount, denominator_source, unit, gaps.
       No ranking or main force strength ranking.
    """
    # 1. Unpack evidence if passed as first argument mapping
    if isinstance(ts_code, Mapping):
        evidence = ts_code
        extracted_ts = None
        for key in ("ts_code", "symbol", "code"):
            val = evidence.get(key)
            if val is not None and str(val).strip():
                extracted_ts = val
                break
        ts_code = extracted_ts
        if trade_date is None:
            for key in ("trade_date", "date", "measurement_date", "as_of"):
                val = evidence.get(key)
                if val is not None and str(val).strip():
                    trade_date = val
                    break
        if net_amount is None:
            for key in ("net_amount", "selected_value", "value", "r0_net", "netamount"):
                if evidence.get(key) is not None:
                    net_amount = evidence[key]
                    break
        if net_amount_unit is None:
            for key in ("net_amount_unit", "selected_unit", "unit", "raw_unit"):
                val = evidence.get(key)
                if val is not None and str(val).strip():
                    net_amount_unit = val
                    break
        if circ_mv is None and evidence.get("circ_mv") is not None:
            circ_mv = evidence.get("circ_mv")
        if circ_mv_unit is None and evidence.get("circ_mv_unit") is not None:
            circ_mv_unit = evidence.get("circ_mv_unit")
        if amount is None and evidence.get("amount") is not None:
            amount = evidence.get("amount")
        if amount_unit is None and evidence.get("amount_unit") is not None:
            amount_unit = evidence.get("amount_unit")

    # 2. Argument aliases
    if ts_code is None:
        for key in ("ts_code", "symbol", "code"):
            val = kwargs.get(key)
            if val is not None and str(val).strip():
                ts_code = val
                break
    if trade_date is None:
        for key in ("trade_date", "date", "as_of"):
            val = kwargs.get(key)
            if val is not None and str(val).strip():
                trade_date = val
                break
    if net_amount is None:
        for key in ("net_amount", "net_value", "r0_net", "netamount"):
            if kwargs.get(key) is not None:
                net_amount = kwargs[key]
                break
    if net_amount_unit is None:
        for key in ("net_amount_unit", "net_unit", "unit", "raw_unit"):
            val = kwargs.get(key)
            if val is not None and str(val).strip():
                net_amount_unit = val
                break

    # 3. Unpack denominators or daily_basic dictionaries
    denom_dict: dict[str, Any] = {}
    if isinstance(denominators, Mapping):
        denom_dict.update(denominators)
    if isinstance(daily_basic, Mapping):
        denom_dict.update(daily_basic)
        if (
            denominator_source is None
            and "source" not in denom_dict
            and "denominator_source" not in denom_dict
        ):
            denominator_source = "tushare.daily_basic"

    if denom_dict:
        if circ_mv is None and denom_dict.get("circ_mv") is not None:
            circ_mv = denom_dict.get("circ_mv")
        if circ_mv_unit is None and denom_dict.get("circ_mv_unit") is not None:
            circ_mv_unit = denom_dict.get("circ_mv_unit")
        if circ_mv_source is None:
            for key in ("circ_mv_source", "source"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    circ_mv_source = val
                    break
        if circ_mv_trade_date is None:
            for key in ("circ_mv_trade_date", "trade_date", "date"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    circ_mv_trade_date = val
                    break
        if circ_mv_ts_code is None:
            for key in ("circ_mv_ts_code", "ts_code", "symbol"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    circ_mv_ts_code = val
                    break

        if amount is None and denom_dict.get("amount") is not None:
            amount = denom_dict.get("amount")
        if amount_unit is None and denom_dict.get("amount_unit") is not None:
            amount_unit = denom_dict.get("amount_unit")
        if amount_source is None:
            for key in ("amount_source", "source"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    amount_source = val
                    break
        if amount_trade_date is None:
            for key in ("amount_trade_date", "trade_date", "date"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    amount_trade_date = val
                    break
        if amount_ts_code is None:
            for key in ("amount_ts_code", "ts_code", "symbol"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    amount_ts_code = val
                    break

        if denominator_source is None:
            for key in ("denominator_source", "source"):
                val = denom_dict.get(key)
                if val is not None and str(val).strip():
                    denominator_source = val
                    break

    # Resolve sources cascade
    if denominator_source is None:
        if circ_mv_source and amount_source and circ_mv_source == amount_source:
            denominator_source = circ_mv_source
        elif circ_mv_source:
            denominator_source = circ_mv_source
        elif amount_source:
            denominator_source = amount_source

    if circ_mv_source is None and denominator_source:
        circ_mv_source = denominator_source
    if amount_source is None and denominator_source:
        amount_source = denominator_source

    gaps: list[str] = []

    # 4. Validate ts_code and trade_date
    norm_ts_code = _normalize_symbol_code(ts_code)
    if not norm_ts_code:
        gaps.append(f"证券代码 ts_code={ts_code!r} 缺失或无效，拒算")

    norm_trade_date = _normalise_date_text(trade_date)
    if not norm_trade_date:
        gaps.append(f"交易日期 trade_date={trade_date!r} 缺失或无法解析为有效日期，拒算")

    # 5. Parse net_amount
    net_dec = decimal_value(net_amount)
    net_in_yuan: Decimal | None = None
    canonical_net_unit: str | None = None
    if net_amount is None:
        gaps.append("资金净额 (net_amount) 缺失，拒算")
    elif net_dec is None:
        gaps.append(f"资金净额 net_amount={net_amount!r} 无法解析为有效数值，拒算")
    elif net_amount_unit is None or not str(net_amount_unit).strip():
        gaps.append("资金净额单位 (net_amount_unit) 缺失，拒算")
    else:
        net_in_yuan, canonical_net_unit, net_err = _to_yuan_decimal(
            net_amount, net_amount_unit, "资金净额"
        )
        if net_err:
            gaps.append(net_err)

    # 6. Calculate net_to_circ_mv
    net_to_circ_mv: DecimalRatio | None = None
    circ_mv_dec = decimal_value(circ_mv)
    if circ_mv is None:
        gaps.append("缺少流通市值 (circ_mv) 数据，流通市值占比 (net_to_circ_mv) 缺失")
    elif circ_mv_dec is None:
        gaps.append(f"流通市值 circ_mv={circ_mv!r} 无法解析为有效数值，拒算流通市值占比")
    elif norm_trade_date is None or norm_ts_code is None or net_in_yuan is None:
        # Prerequisites not met, error already in gaps
        pass
    else:
        circ_has_date = circ_mv_trade_date is not None and bool(str(circ_mv_trade_date).strip())
        circ_date = _normalise_date_text(circ_mv_trade_date) if circ_has_date else None
        circ_code = _normalize_symbol_code(circ_mv_ts_code) if circ_mv_ts_code else None
        if circ_has_date and not circ_date:
            gaps.append(
                f"分母交易日非法: circ_mv 交易日 '{circ_mv_trade_date}' 无法解析为有效日期，拒算"
            )
        elif circ_date and circ_date != norm_trade_date:
            gaps.append(
                f"跨交易日拒算: circ_mv 交易日 '{circ_mv_trade_date}' 与请求交易日 '{trade_date}' 不一致"
            )
        elif circ_code and circ_code != norm_ts_code:
            gaps.append(
                f"跨证券拒算: circ_mv 证券代码 '{circ_mv_ts_code}' 与请求证券代码 '{ts_code}' 不一致"
            )
        elif circ_mv_unit is None or not str(circ_mv_unit).strip():
            gaps.append("流通市值单位 (circ_mv_unit) 缺失，不得默认单位，流通市值占比拒算")
        else:
            circ_in_yuan, canonical_circ_unit, circ_err = _to_yuan_decimal(
                circ_mv, circ_mv_unit, "流通市值"
            )
            if circ_err:
                gaps.append(circ_err)
            elif circ_in_yuan <= Decimal("0"):
                gaps.append(f"流通市值分母非正 (circ_mv={circ_mv_dec})，零或负分母拒算")
            else:
                net_to_circ_mv = DecimalRatio(net_in_yuan / circ_in_yuan)

    # 7. Calculate net_to_amount
    net_to_amount: DecimalRatio | None = None
    amount_dec = decimal_value(amount)
    if amount is None:
        gaps.append("缺少成交额 (amount) 数据，成交额占比 (net_to_amount) 缺失")
    elif amount_dec is None:
        gaps.append(f"成交额 amount={amount!r} 无法解析为有效数值，拒算成交额占比")
    elif norm_trade_date is None or norm_ts_code is None or net_in_yuan is None:
        # Prerequisites not met, error already in gaps
        pass
    else:
        amt_has_date = amount_trade_date is not None and bool(str(amount_trade_date).strip())
        amt_date = _normalise_date_text(amount_trade_date) if amt_has_date else None
        amt_code = _normalize_symbol_code(amount_ts_code) if amount_ts_code else None
        if amt_has_date and not amt_date:
            gaps.append(
                f"分母交易日非法: amount 交易日 '{amount_trade_date}' 无法解析为有效日期，拒算"
            )
        elif amt_date and amt_date != norm_trade_date:
            gaps.append(
                f"跨交易日拒算: amount 交易日 '{amount_trade_date}' 与请求交易日 '{trade_date}' 不一致"
            )
        elif amt_code and amt_code != norm_ts_code:
            gaps.append(
                f"跨证券拒算: amount 证券代码 '{amount_ts_code}' 与请求证券代码 '{ts_code}' 不一致"
            )
        elif amount_unit is None or not str(amount_unit).strip():
            gaps.append("成交额单位 (amount_unit) 缺失，不得默认单位，成交额占比拒算")
        else:
            amt_in_yuan, canonical_amt_unit, amt_err = _to_yuan_decimal(
                amount, amount_unit, "成交额"
            )
            if amt_err:
                gaps.append(amt_err)
            elif amt_in_yuan <= Decimal("0"):
                gaps.append(f"成交额分母非正 (amount={amount_dec})，零或负分母拒算")
            else:
                net_to_amount = DecimalRatio(net_in_yuan / amt_in_yuan)

    # 8. Status determination
    if net_to_circ_mv is not None and net_to_amount is not None:
        status = "available"
    elif net_to_circ_mv is not None or net_to_amount is not None:
        status = "partial"
    else:
        status = "unavailable"

    canonical_circ_unit = (
        _normalize_scale_metric_unit(circ_mv_unit)[1] if circ_mv_unit else None
    )
    canonical_amt_unit = (
        _normalize_scale_metric_unit(amount_unit)[1] if amount_unit else None
    )

    return {
        "ts_code": norm_ts_code or str(ts_code or ""),
        "trade_date": norm_trade_date or str(trade_date or ""),
        "net_amount": net_dec,
        "net_amount_raw": str(net_amount) if net_amount is not None else None,
        "net_amount_unit": canonical_net_unit or (str(net_amount_unit) if net_amount_unit else None),
        "unit": canonical_net_unit or (str(net_amount_unit) if net_amount_unit else "亿元"),
        "net_to_circ_mv": net_to_circ_mv,
        "net_to_circ_mv_text": _decimal_text(net_to_circ_mv) if net_to_circ_mv is not None else None,
        "net_to_amount": net_to_amount,
        "net_to_amount_text": _decimal_text(net_to_amount) if net_to_amount is not None else None,
        "net_circ_mv_ratio": net_to_circ_mv,
        "net_amount_ratio": net_to_amount,
        "circ_mv": circ_mv_dec,
        "circ_mv_unit": canonical_circ_unit or (str(circ_mv_unit) if circ_mv_unit else None),
        "circ_mv_source": circ_mv_source,
        "amount": amount_dec,
        "amount_unit": canonical_amt_unit or (str(amount_unit) if amount_unit else None),
        "amount_source": amount_source,
        "denominator_source": denominator_source,
        "denominator_sources": {
            "circ_mv": circ_mv_source,
            "amount": amount_source,
        },
        "denominator_units": {
            "circ_mv": canonical_circ_unit or (str(circ_mv_unit) if circ_mv_unit else None),
            "amount": canonical_amt_unit or (str(amount_unit) if amount_unit else None),
        },
        "status": status,
        "gaps": gaps,
        "gap_list": gaps,
    }


# Public alias
compute_fund_flow_scale_metrics = calculate_fund_flow_scale_metrics

