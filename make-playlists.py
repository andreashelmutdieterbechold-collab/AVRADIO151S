#!/usr/bin/env python3
"""Generate one numbered M3U per radio source, in JSON insertion order."""
import argparse
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--nas", required=True, type=ipaddress.IPv4Address)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    stations = json.loads(args.config.read_text(encoding="utf-8"))
    if not isinstance(stations, dict) or not 1 <= len(stations) <= 99:
        p.error("Expected 1 to 99 sources")
    result = []
    for num, (key, station) in enumerate(stations.items(), 1):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", key):
            p.error(f"Invalid key: {key!r}")
        name = " ".join(station["name"].split())
        url = urlsplit(station["url"])
        if url.scheme not in ("http", "https") or not url.hostname:
            p.error(f"Invalid URL for {key}")
        if url.hostname == "example.org":
            p.error(f"Replace the placeholder URL for {key} first")
        if not name or len(name) > 100 or any(c in name for c in "/\\"):
            p.error(f"Invalid name for {key}")
        filename = f"{num:02d}-{name}.m3u"
        body = f"#EXTM3U\n#EXTINF:-1,{name}\nhttp://{args.nas}:52003/{key}.mp3\n"
        result.append((filename, body))
    # Never overwrite existing or imported lists.
    args.output.mkdir(mode=0o700, exist_ok=False)
    for filename, body in result:
        with (args.output / filename).open("x", encoding="utf-8") as f:
            f.write(body)
        print(filename)

if __name__ == "__main__":
    main()
