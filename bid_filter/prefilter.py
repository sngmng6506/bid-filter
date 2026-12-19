"""Local hard constraints; API query filters are hints, never guarantees."""
from collections import Counter
from datetime import datetime
from .valuation import money, parse_time, KST


def prefilter(data, budget=500_000, regions=None, agency=None, keyword=None,
              include_excluded=False, now=None):
    if budget <= 0:
        raise ValueError("Budget must be positive")
    now = now or parse_time(data.get("observed_at")) or datetime.now(KST)
    if now.tzinfo is None:
        raise ValueError("Filter time must be timezone-aware")
    accepted, excluded, counts = [], [], Counter()
    for lot in data["lots"]:
        reasons = []
        price = money(lot.get("minimum_bid"))
        starts, ends = parse_time(lot.get("starts_at")), parse_time(lot.get("ends_at"))
        if not lot.get("lot_id"):
            reasons.append("missing_identity")
        if lot.get("bid_status_code") != "0002":
            reasons.append("not_in_progress")
        if starts is None or ends is None or not starts <= now < ends:
            reasons.append("outside_bid_period")
        if lot.get("price_basis") != "total":
            reasons.append("non_total_or_unknown_price")
        if price is None or price <= 0:
            reasons.append("unknown_minimum_bid")
        elif price > budget:
            reasons.append("over_budget")
        if regions and lot.get("region") not in regions:
            reasons.append("outside_requested_region")
        # A batch flag alone cannot establish profitability; retain for
        # component-level review but valuation will hold it.
        if agency and agency.casefold() not in str(lot.get("agency") or "").casefold():
            reasons.append("agency_mismatch")
        if keyword and keyword.casefold() not in str(lot.get("title") or "").casefold():
            reasons.append("keyword_mismatch")
        if reasons:
            counts.update(reasons)
            if include_excluded:
                excluded.append({**lot, "prefilter_reasons": reasons})
        else:
            accepted.append(lot)
    accepted.sort(key=lambda x: (parse_time(x["ends_at"]), x["minimum_bid"], x["lot_id"]))
    result = {**data, "lots": accepted, "prefilter": {
        "evaluated_at": now.isoformat(), "budget": budget,
        "agency": agency, "keyword": keyword, "fetched": len(data["lots"]),
        "passed": len(accepted), "excluded": len(data["lots"]) - len(accepted),
        "reason_counts": dict(sorted(counts.items())),
        "scope": "fetched_rows_only",
    }}
    if include_excluded:
        result["excluded_lots"] = excluded
    else:
        result.pop("excluded_lots", None)
    return result


def summary(data):
    """Short console output; full records remain in the UTF-8 file."""
    return {k: v for k, v in data.items() if k not in ("lots", "comparables", "excluded_lots")} | {
        "lots": [{k: lot.get(k) for k in (
            "lot_id", "title", "agency", "region", "district",
            "minimum_bid", "ends_at", "batch_bid", "model"
        )} for lot in data["lots"]]
    }
