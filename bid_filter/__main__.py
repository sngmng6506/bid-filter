import argparse
import json
import os
from datetime import datetime
from .valuation import screen, Policy, parse_time
from .onbid import Onbid, normalize
from .research import research


def main():
    parser = argparse.ArgumentParser(description="Evidence-first auction candidate filter")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("collect", help="Fetch public auction listings; review before scoring")
    scan.add_argument("--region", default="경기도")
    scan.add_argument("--budget", type=int, default=500000)
    scan.add_argument("--pages", type=int, default=5)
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
        result = Onbid(os.getenv("ONBID_SERVICE_KEY")).list(args.region, args.budget, args.pages)
        result = {"truncated": result["truncated"], "lots": [normalize(x) for x in result["items"]]}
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
    main()
