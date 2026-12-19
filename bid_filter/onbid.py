"""Read-only Onbid client. No bidding or authentication beyond the API key."""
import json
import os
from urllib.parse import urlencode, unquote
from urllib.request import urlopen
from urllib.error import URLError
from .valuation import money

BASE = "https://apis.data.go.kr/B010003"
LIST_PATH = "OnbidMvastListSrvc2/getMvastCltrList2"
DETAIL_PATH = "OnbidMvastDtlSrvc2/getMvastDtlInf2"


def decode_response(payload):
    response = payload.get("response", payload)
    header = response.get("header", {})
    code = str(header.get("resultCode", ""))
    if code not in ("00", "0000", "0"):
        raise RuntimeError("Onbid response failed or missing success header (code: %s)" % code)
    body = response.get("body")
    if not isinstance(body, dict):
        raise RuntimeError("Onbid response has no body")
    items = body.get("items", [])
    if isinstance(items, dict):
        items = items.get("item", [])
    if items is None or items == "":
        items = []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise RuntimeError("Unexpected Onbid items schema")
    total = money(body.get("totalCount"))
    return items, total


class Onbid:
    def __init__(self, key, list_path=None):
        if not key:
            raise ValueError("Set ONBID_SERVICE_KEY to your public-data API key")
        self.key = unquote(key)
        self.list_path = list_path or os.getenv("ONBID_LIST_PATH", LIST_PATH)

    def request(self, path, **params):
        query = urlencode({"serviceKey": self.key, "resultType": "json", **params})
        try:
            with urlopen(f"{BASE}/{path}?{query}", timeout=30) as response:
                return decode_response(json.load(response))
        except (URLError, TimeoutError, ValueError):
            # Do not include a URL that contains the API key in errors.
            raise RuntimeError("Onbid request failed; verify API approval, operation and connectivity") from None

    def list(self, region="경기도", budget=500_000, pages=5, rows=50):
        if pages < 1 or rows < 1 or budget < 1:
            raise ValueError("Positive pages, rows, budget required")
        output, seen = [], set()
        for page in range(1, pages+1):
            items, total = self.request(self.list_path, pageNo=page, numOfRows=rows,
                prptDivCd="0005,0004,0002,0010,0007,0003,0006,0008,0011,0013", pvctTrgtYn="N",
                dspsMthodCd="0001", bidDivCd="0001", lctnSdnm=region,
                lowstBidPrcEnd=budget)
            for item in items:
                identity = (item.get("cltrMngNo"), item.get("pbctCdtnNo"))
                if all(identity) and identity in seen:
                    continue
                seen.add(identity)
                output.append(item)
            if not items or (total is not None and page*rows >= total):
                return {"items": output, "truncated": False}
        return {"items": output, "truncated": True}

    def detail(self, number, condition=None):
        params = {"cltrMngNo": number}
        if condition:
            params["pbctCdtnNo"] = condition
        return self.request(DETAIL_PATH, **params)[0]


def normalize(item):
    number = item.get("cltrMngNo")
    condition = item.get("pbctCdtnNo")
    return {
        "lot_id": f"{number}:{condition}" if number and condition else None,
        "title": item.get("onbidCltrNm"),
        "region": item.get("lctnSdnm"),
        "minimum_bid": money(item.get("lowstBidPrc")),
        "starts_at": item.get("bidStDtm"),
        "ends_at": item.get("bidClDtm"),
        "source_url": "https://www.onbid.co.kr/",
        "model": None, "quantity": None, "cost": None,
        "resale_factor": None, "reviewed": False, "resale_allowed": None,
        "raw": item,
    }
