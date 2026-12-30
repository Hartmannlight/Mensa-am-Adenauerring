"""Read JSON logs from stdin and share only operational fields."""

import json
import re
import sys


def export(line: str) -> dict | None:
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("level") not in ("WARNING", "ERROR", "CRITICAL"):
        return None
    output = {"level": record["level"]}
    for key in ("timestamp", "logger", "event", "job", "operation", "reason"):
        value = record.get(key)
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:+-]{1,80}", value):
            output[key] = value
    for key in ("status", "discord_code", "attempt", "duration_seconds"):
        if type(record.get(key)) in (int, float):
            output[key] = record[key]
    return output


if __name__ == "__main__":
    for line in sys.stdin:
        if result := export(line):
            print(json.dumps(result, ensure_ascii=False))
