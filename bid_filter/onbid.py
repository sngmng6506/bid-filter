"""Read-only Onbid client and conservative list-response normalization."""
import json
import os
import re
from datetime import datetime
from urllib.parse import urlencode, unquote
from urllib.request import urlopen
from urllib.error import URLError, HTTPError
from .valuation import money, parse_time, KST

BASE = "https://apis.data.go.kr/B010003"
LIST_PATH = "OnbidMvastListSrvc2/getMvastCltrList2"
DETAIL_PATH = "OnbidMvastDtlSrvc2/getMvastDtlInf2"
REGIONS = ("서울특별시", "경기도", "인천광역시")
PROPERTY_TYPES = "0005,0004,0002,0010,0007,0003,0006,0008,0011,0013"


class OnbidError(RuntimeError):
    """Public diagnostic only: never include credential-bearing request URLs."""


def decode_response(payload):
    if not isinstance(payload, dict):
        raise OnbidError("Onbid response is not a JSON object")
    response = payload.get("response", payload)
    if not isinstance(response, dict):
        raise OnbidError("Onbid response envelope is invalid")
    header = response.get("header", {})
    if not isinstance(header, dict):
        raise OnbidError("Onbid response header is invalid")
    code = str(header.get("resultCode", ""))
    if code not in ("00", "0000", "0"):
        # Only show numeric gateway codes, not arbitrary messages or URLs.
        safe = code if re.fullmatch(r"[0-9]{1,4}", code) else "unknown"
        raise OnbidError(f"Onbid API unsuccessful (code={safe}); check service approval and quota")
    body = response.get("body")
    if not isinstance(body, dict):
        raise OnbidError("Onbid response has no body")
    items = body.get("items", [])
    if isinstance(items, dict):
        items = items.get("item", [])
    if items is None or items == "":
        items = []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise OnbidError("Unexpected Onbid items schema")
    total = money(body.get("totalCount"))
    return items, total


def _code(value):
    s = str(value or "").strip()
    return s.zfill(4) if s.isdigit() and len(s) <= 4 else None


def _id(item):
    number = str(item.get("cltrMngNo") or "").strip()
    condition = str(item.get("pbctCdtnNo") or "").strip()
    return f"{number}:{condition}" if number and condition else None


def _display_price(value):
    # API display field is authoritative: hidden, unknown, and textual ranges
    # must never be treated as a visible bid. Reject ambiguous formats.
    if value is None or isinstance(value, bool):
        return None
    s = str(value).strip()
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)\s*원?", s):
        return None
    return money(s.removesuffix("원").strip())


def _iso(value):
    parsed = parse_time(value)
    return parsed.astimezone(KST).isoformat() if parsed else None


class Onbid:
    def __init__(self, key, list_path=None):
        if not key:
            raise OnbidError("ONBID_SERVICE_KEY missing; request API usage on data.go.kr")
        self.key = unquote(key)
        self.list_path = list_path or os.getenv("ONBID_LIST_PATH", LIST_PATH)
        if not re.fullmatch(r"[A-Za-z0-9]+/[A-Za-z0-9]+", self.list_path):
            raise OnbidError("Invalid ONBID_LIST_PATH")

    def request(self, path, **params):
        query = urlencode({"serviceKey": self.key, "resultType": "json", **params})
        try:
            with urlopen(f"{BASE}/{path}?{query}", timeout=30) as response:
                return decode_response(json.load(response))
        except HTTPError as exc:
            raise OnbidError(f"Onbid HTTP {exc.code}; verify API approval or quota") from None
        except (URLError, TimeoutError, ValueError):
            raise OnbidError("Onbid request or JSON decoding failed; check service and connectivity") from None

    def list(self, region="경기도", budget=500_000, pages=5, rows=50):
        if pages < 1 or not 1 <= rows <= 100 or budget < 1:
            raise ValueError("Positive pages/budget required, rows must be 1–100")
        output, seen, warnings = [], set(), []
        fetched = 0
        last_total = None
        for page in range(1, pages + 1):
            items, total = self.request(self.list_path, pageNo=page, numOfRows=rows,
                prptDivCd=PROPERTY_TYPES, pvctTrgtYn="N", dspsMthodCd="0001",
                bidDivCd="0001", lctnSdnm=region, lowstBidPrcEnd=budget)
            fetched += 1
            if last_total is not None and total is not None and last_total != total:
                warnings.append("total_changed_during_pagination")
            last_total = total
            new_count = 0
            for item in items:
                identity = _id(item)
                if identity is None:
                    warnings.append("missing_listing_identity")
                elif identity in seen:
                    warnings.append("duplicate_listing_identity")
                    continue
                else:
                    seen.add(identity)
                output.append(item)
                new_count += 1
            if not items:
                if total is None or len(output) < total:
                    warnings.append("empty_page_before_confirmed_end")
                break
            if new_count == 0:
                warnings.append("pagination_repeated_without_progress")
                break
            if total is not None and len(output) >= total:
                break
        complete = last_total is not None and len(output) == last_total and not warnings
        return {"items": output, "region": region, "pages_fetched": fetched,
                "reported_total": last_total, "truncated": not complete,
                "warnings": sorted(set(warnings))}

    def detail(self, number, condition=None):
        params = {"cltrMngNo": number}
        if condition:
            params["pbctCdtnNo"] = condition
        return self.request(DETAIL_PATH, **params)[0]


def normalize(item, observed_at=None):
    observed_at = observed_at or datetime.now(KST)
    display = item.get("lowstBidPrcIndctCont")
    basis_code = _code(item.get("totalamtUnpcDivCd"))
    price_basis = {"0001": "total", "0002": "unit"}.get(basis_code, "unknown")
    # Even if a legacy numeric field is present, an explicitly hidden display
    # price must not be mapped into the numeric bid used for scoring.
    bid = _display_price(display) if price_basis == "total" else None
    quantity_description = item.get("qntyCont")
    return {
        "lot_id": _id(item),
        "title": item.get("onbidCltrNm"),
        "region": item.get("lctnSdnm"),
        "district": item.get("lctnSggnm"),
        "agency": item.get("orgNm") or item.get("rqstOrgNm"),
        "category": item.get("cltrUsgSclsCtgrNm"),
        "property_type": item.get("prptDivNm"),
        "storage_location": item.get("cltrCstdPlcNm"),
        "auction_ids": {k: item.get(k) for k in ("onbidCltrno", "onbidPbancNo", "pbctCdtnNo", "pbctNo")},
        "minimum_bid": bid,
        "price_basis": price_basis,
        "minimum_bid_display": display,
        "appraisal": money(item.get("apslEvlAmt")),
        "starts_at": _iso(item.get("cltrBidBgngDt")),
        "ends_at": _iso(item.get("cltrBidEndDt")),
        "bid_status_code": _code(item.get("pbctStatCd")),
        "bid_status": item.get("pbctStatNm"),
        "batch_bid": {"Y": True, "N": False}.get(item.get("batcBidYn")),
        "source_url": "https://www.onbid.co.kr/",
        "source": "onbid_api",
        "observed_at": observed_at.astimezone(KST).isoformat(),
        "model": item.get("mdlNm") or None,
        "manufacturer": item.get("cltrMkrNm") or None,
        "quantity_description": quantity_description,
        # Quantity text can mean weight, count or mixed items: review required.
        "quantity": None,
        "cost": None, "resale_factor": None,
        "reviewed": False, "resale_allowed": None,
        "raw": item,
    }


def snapshot(regional_results, observed_at=None):
    observed_at = observed_at or datetime.now(KST)
    lots = []
    seen = set()
    duplicates = 0
    for region in regional_results:
        for item in region["items"]:
            identity = _id(item)
            if identity is not None and identity in seen:
                duplicates += 1
                continue
            if identity is not None:
                seen.add(identity)
            lots.append(normalize(item, observed_at))
    return {
        "schema_version": 2, "observed_at": observed_at.isoformat(),
        "truncated": any(r["truncated"] for r in regional_results) or bool(duplicates),
        "duplicate_count": duplicates,
        "regions": [{k: v for k, v in r.items() if k != "items"} for r in regional_results],
        "lots": lots, "comparables": [],
    }
