#!/usr/bin/env python3
"""Shows discounted games from your itch.io collections."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests

JSON = dict[str, Any]

API = "https://api.itch.io"
CACHE = Path.home() / ".cache" / "itch_sales.json"
CACHE_TTL = 3600  # seconds

s = requests.Session()
s.headers["User-Agent"] = "itch-sale-checker/0.1"


def api_get(path: str, key: str, **params: Any) -> JSON:
    r = s.get(f"{API}{path}", params=params,
              headers={"Authorization": f"Bearer {key}"}, timeout=20)
    r.raise_for_status()
    return r.json()


def my_collections(key: str) -> list[JSON]:
    return api_get("/profile/collections", key).get("collections", [])


def collection_games(key: str, cid: str) -> list[JSON]:
    games: list[JSON] = []
    page = 1
    while True:
        d = api_get(f"/collections/{cid}/collection-games", key, page=page)
        items = d.get("collection_games", [])
        if not items:
            return games
        games += [i["game"] for i in items if i.get("game")]
        page += 1


def fetch_data_json(url: str) -> JSON:
    r = s.get(url.rstrip("/") + "/data.json", timeout=20)
    if r.status_code == 429:
        time.sleep(10)
        r = s.get(url.rstrip("/") + "/data.json", timeout=20)
    r.raise_for_status()
    return r.json()


def load_cache() -> dict[str, JSON]:
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def save_cache(cache: dict[str, JSON]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache))
    tmp.replace(CACHE)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", nargs="*", default=[],
                    help="Additional collection IDs (including other users')")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args()

    key = os.environ.get("ITCH_API_KEY")
    if not key:
        sys.exit("Please set ITCH_API_KEY.")

    cols = {str(c["id"]): c["title"] for c in my_collections(key)}
    for cid in a.extra:
        cols.setdefault(str(cid), f"Collection {cid}")

    games: dict[str, tuple[str, list[str]]] = {}
    for cid, title in cols.items():
        try:
            for g in collection_games(key, cid):
                url = g.get("url")
                if url:
                    games.setdefault(url, (g.get("title", url), []))[1].append(title)
        except requests.HTTPError as e:
            print(f"! Collection {cid} ({title}): {e}", file=sys.stderr)

    print(f"{len(cols)} collections, {len(games)} unique games", file=sys.stderr)

    cache: dict[str, JSON] = {} if a.no_cache else load_cache()
    now = time.time()
    hits: list[JSON] = []

    try:
        for i, (url, (title, in_cols)) in enumerate(sorted(games.items()), 1):
            if i % 25 == 0:
                print(f"  {i}/{len(games)}", file=sys.stderr)
            entry = cache.get(url)
            if entry and now - entry["ts"] < CACHE_TTL:
                data = entry["data"]
            else:
                try:
                    data = fetch_data_json(url)
                except (requests.RequestException, ValueError) as e:
                    print(f"! {url}: {e}", file=sys.stderr)
                    continue
                cache[url] = {"ts": now, "data": data}
                time.sleep(a.delay)
            sale = data.get("sale")
            if sale and (sale.get("rate") or 0) > 0:
                hits.append({
                    "title": data.get("title", title),
                    "price": data.get("price", "?"),
                    "orig": data.get("original_price", "?"),
                    "rate": sale.get("rate"),
                    "end": sale.get("end_date", "?"),
                    "cols": ", ".join(in_cols),
                    "url": url,
                })
    finally:
        save_cache(cache)

    hits.sort(key=lambda h: -(h["rate"] or 0))
    if not hits:
        print("Nothing on sale right now.")
        return
    for h in hits:
        print(f"-{h['rate']}%  {h['title']}: {h['price']} (was {h['orig']}) "
              f"until {h['end']}\n      [{h['cols']}] {h['url']}")


if __name__ == "__main__":
    main()
