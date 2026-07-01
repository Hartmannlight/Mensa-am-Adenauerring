"""Small diagnostic command-line client."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .client import MensaApiClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect Mensa KA daily data")
    subparsers = parser.add_subparsers(dest="command", required=True)
    fetch = subparsers.add_parser("fetch", help="fetch and summarize one day")
    fetch.add_argument("--date", type=date.fromisoformat, help="service date (YYYY-MM-DD)")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "fetch":
        service_date = args.date or datetime.now(ZoneInfo("Europe/Berlin")).date()
        with MensaApiClient() as client:
            snapshot = client.fetch_day(service_date)
        print(
            f"{len(snapshot.canteens)} canteens, {len(snapshot.lines)} lines "
            f"and {len(snapshot.meals)} meals for {service_date}"
        )
    return 0
