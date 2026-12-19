"""Deterministic valuation, independent of any AI-generated claims."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal, ROUND_FLOOR
from urllib.parse import urlsplit

KST = timezone(timedelta(hours=9))

@dataclass(frozen=True)
class Policy:
    budget: int = 500_000
    min_profit: int = 50_000
    margin: Decimal = Decimal("0.25")
    min_comps: int = 3
    ask_discount: Decimal = Decimal("0.20")
    max_age_days: int = 90
    regions: tuple = ("서울", "경기", "인천")

    def __post_init__(self):
        if (self.budget <= 0 or self.min_profit < 0 or self.min_comps < 3
                or self.max_age_days < 0 or not 0 <= self.margin < 1
                or not 0 <= self.ask_discount < 1):
            raise ValueError("Invalid screening policy")


def money(value):
    """Never interpret absent, private, negative or malformed prices as zero."""
    if isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value).replace(",", "").strip())
        return int(d) if d.is_finite() and d >= 0 and d == d.to_integral_value() else None
    except (ArithmeticError, ValueError):
        return None


def parse_time(value):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value))
    except ValueError:
        for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d"):
            try:
                d = datetime.strptime(str(value), fmt)
                break
            except ValueError:
                pass
        else:
            return None
    # Date-only values are too ambiguous for live screening.
    if len(str(value)) in (8, 10):
        return None
    return d if d.tzinfo else d.replace(tzinfo=KST)


def valid_url(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme in ("https", "http") and bool(parsed.hostname)
    except (ValueError, TypeError):
        return False


def evaluate(lot, comps, policy=Policy(), now=None):
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    reasons = []
    if not lot.get("lot_id"):
        reasons.append("missing_lot_identity")
    if lot.get("source") == "onbid_api":
        if lot.get("bid_status_code") != "0002":
            reasons.append("api_status_not_open")
        if lot.get("price_basis") != "total":
            reasons.append("not_confirmed_total_price")
        observed = parse_time(lot.get("observed_at"))
        if observed is None or not timedelta(0) <= now - observed <= timedelta(hours=24):
            reasons.append("stale_or_unconfirmed_snapshot")
        if lot.get("batch_bid") is not False:
            reasons.append("batch_or_unknown_bid_requires_component_review")
    bid = money(lot.get("minimum_bid"))
    cost = money(lot.get("cost"))
    qty = money(lot.get("quantity"))
    factor = lot.get("resale_factor")
    try:
        factor = Decimal(str(factor))
        if not factor.is_finite() or not 0 < factor <= 1:
            factor = None
    except (ArithmeticError, ValueError):
        factor = None
    start, end = parse_time(lot.get("starts_at")), parse_time(lot.get("ends_at"))
    if start is None or end is None or not start <= now < end:
        reasons.append("not_confirmed_open")
    if not any(str(lot.get("region", "")).startswith(r) for r in policy.regions):
        reasons.append("outside_or_unknown_region")
    if bid is None or bid <= 0:
        reasons.append("unknown_minimum_bid")
    if cost is None:
        reasons.append("unknown_cost")
    if qty is None or qty <= 0:
        reasons.append("unknown_quantity")
    if factor is None:
        reasons.append("unknown_resale_factor")
    if lot.get("reviewed") is not True or lot.get("resale_allowed") is not True:
        reasons.append("lot_not_reviewed_or_resale_unconfirmed")
    if not valid_url(lot.get("source_url")):
        reasons.append("missing_lot_source")
    model = str(lot.get("model") or "").strip().casefold()
    if not model:
        reasons.append("unknown_model")

    evidence = []
    seen = set()
    for comp in comps:
        if comp.get("lot_id") != lot.get("lot_id"):
            continue
        if comp.get("reviewed") is not True or comp.get("comparable") is not True:
            continue
        if not model or str(comp.get("model") or "").strip().casefold() != model:
            continue
        url = comp.get("url")
        if not valid_url(url):
            continue
        p = urlsplit(url)
        key = (p.hostname.lower(), p.path.rstrip("/") or "/",
               p.query if p.path in ("", "/") else "")
        if key in seen:
            continue
        price = money(comp.get("unit_price"))
        if price is None or price <= 0 or comp.get("kind") not in ("sold", "asking"):
            continue
        try:
            observed = date.fromisoformat(comp["observed_on"])
            age = (now.astimezone(KST).date() - observed).days
        except (KeyError, ValueError, TypeError):
            continue
        if not 0 <= age <= policy.max_age_days:
            continue
        seen.add(key)
        adjusted = Decimal(price)
        if comp["kind"] == "asking":
            adjusted *= 1 - policy.ask_discount
        evidence.append((int(adjusted), url, comp["kind"]))
    if len(evidence) < policy.min_comps:
        reasons.append("insufficient_reviewed_comparables")

    result = {
        "lot_id": lot.get("lot_id"), "title": lot.get("title"),
        "source_url": lot.get("source_url"), "ends_at": lot.get("ends_at"),
        "minimum_bid": bid, "cost": cost, "evidence_count": len(evidence),
        "evidence": [{"adjusted_unit_price": p, "url": u, "kind": k}
                     for p, u, k in evidence],
        "status": "HOLD", "reasons": reasons,
        "conservative_value": None, "maximum_bid": None,
        "profit_at_minimum": None, "margin_at_minimum": None,
    }
    if reasons:
        return result
    prices = sorted(p for p, _, _ in evidence)
    # Lower empirical quartile, not a statistical confidence bound.
    unit = prices[(len(prices)-1)//4]
    value = int((Decimal(unit)*qty*factor).to_integral_value(rounding=ROUND_FLOOR))
    cap = min(policy.budget-cost,
              value-cost-policy.min_profit,
              int((value*(1-policy.margin)-cost).to_integral_value(rounding=ROUND_FLOOR)))
    profit = value-bid-cost
    result.update(conservative_value=value, maximum_bid=max(0, cap),
                  profit_at_minimum=profit,
                  margin_at_minimum=float(Decimal(profit)/value) if value else None,
                  status="CANDIDATE" if bid <= cap else "REJECT",
                  reasons=[] if bid <= cap else ["minimum_exceeds_bid_cap"])
    return result


def screen(lots, comps, policy=Policy(), now=None):
    rows = [evaluate(lot, comps, policy, now) for lot in lots]
    return sorted(rows, key=lambda row: (
        row["status"] != "CANDIDATE", -(row["profit_at_minimum"] or 0)))
