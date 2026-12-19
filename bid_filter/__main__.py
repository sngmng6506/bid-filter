import argparse
import json
import os
from datetime import datetime
import sys
from .valuation import screen, Policy, parse_time
from .onbid import Onbid, OnbidError, REGIONS, decode_response, snapshot
from .research import research
from .prefilter import prefilter, summary


def main():
    parser = argparse.ArgumentParser(description="Evidence-first auction candidate filter")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("collect", help="Fetch public auction listings; review before scoring")
    scan.add_argument("--region", choices=REGIONS, action="append", help="repeat for multiple; default all three")
    scan.add_argument("--budget", type=int, default=500000)
    scan.add_argument("--pages", type=int, default=5)
    scan.add_argument("--rows", type=int, default=50)
    scan.add_argument("--agency", help="optional agency name substring, e.g. 경찰")
    scan.add_argument("--keyword", help="optional lot title substring")
    scan.add_argument("--include-excluded", action="store_true", help="retain excluded raw records separately")
    scan.add_argument("--output", help="write full UTF-8 JSON file and print summary")
    replay = sub.add_parser("import-onbid", help="Normalize a saved raw API response (no key needed)")
    replay.add_argument("input")
    replay.add_argument("--observed-at", required=True)
    detail = sub.add_parser("detail")
    detail.add_argument("number")
    detail.add_argument("--condition")
    ai = sub.add_parser("research", help="AI-assisted market research, manual approval required")
    ai.add_argument("input", help="JSON containing lots")
    ai.add_argument("lot_id")
    score = sub.add_parser("screen")
    score.add_argument("input")
    score.add_argument("--all", action="store_true", help="Include rejected/held listings")
    score.add_argument("--as-of", help="ISO datetime for reproducible backtests")
    args = parser.parse_args()
    if args.command == "collect":
        client = Onbid(os.getenv("ONBID_SERVICE_KEY"))
        regions = args.region or REGIONS
        result = snapshot([client.list(region, args.budget, args.pages, args.rows)
                           for region in regions])
        result = prefilter(result, args.budget, regions, args.agency, args.keyword,
                           args.include_excluded)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as file:
                json.dump(result, file, ensure_ascii=False, indent=2)
            result = summary(result)
            result["output_file"] = args.output
    elif args.command == "import-onbid":
        observed = parse_time(args.observed_at)
        if observed is None:
            parser.error("--observed-at must be a datetime including time")
        with open(args.input, encoding="utf-8") as file:
            items, total = decode_response(json.load(file))
        result = snapshot([{"items": items, "region": "imported", "pages_fetched": 1,
                            "reported_total": total, "truncated": total != len(items),
                            "warnings": ["single_page_import"]}], observed)
    elif args.command == "detail":
        result = Onbid(os.getenv("ONBID_SERVICE_KEY")).detail(args.number, args.condition)
    elif args.command == "research":
        with open(args.input, encoding="utf-8") as file:
            data = json.load(file)
        lots = [x for x in data["lots"] if x["lot_id"] == args.lot_id]
        if len(lots) != 1:
            parser.error("lot_id must match exactly one lot")
        result = research(lots[0], os.getenv("OPENAI_MODEL"))
    else:
        with open(args.input, encoding="utf-8") as file:
            data = json.load(file)
        now = parse_time(args.as_of) if args.as_of else None
        if args.as_of and now is None:
            parser.error("--as-of must be an ISO datetime including time")
        result = screen(data["lots"], data.get("comparables", []), now=now)
        if not args.all:
            result = [x for x in result if x["status"] == "CANDIDATE"]
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OnbidError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)
