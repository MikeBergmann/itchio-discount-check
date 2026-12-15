#!/usr/bin/env python3
"""Shows discounted games from your itch.io collections."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Any

import requests

type JSON = dict[str, Any]

API = "https://api.itch.io"
CACHE = Path.home() / ".cache" / "itch_sales.json"
CACHE_TTL = 3600  # seconds
STATE = Path.home() / ".cache" / "itch_last_mail.json"
COVERS = Path.home() / ".cache" / "itch_covers"

session = requests.Session()
session.headers["User-Agent"] = "itch-sale-checker/0.1"


@dataclass
class Hit:
    title: str
    price: str
    orig: str
    rate: int
    end: str
    cols: str
    url: str
    cover: str | None
    img: Path | None = None


def api_get(path: str, key: str, **params: Any) -> JSON:
    r = session.get(f"{API}{path}", params=params,
              headers={"Authorization": f"Bearer {key}"}, timeout=20)
    r.raise_for_status()
    return r.json()


def my_collections(key: str) -> list[JSON]:
    return api_get("/profile/collections", key).get("collections", [])


def collection_games(key: str, cid: str) -> Iterator[JSON]:
    """page by page, so games from earlier pages do not get lost in a later error"""
    page = 1
    while True:
        d = api_get(f"/collections/{cid}/collection-games", key, page=page)
        items = d.get("collection_games", [])
        if not items:
            return
        yield from (i["game"] for i in items if i.get("game"))
        page += 1


def fetch_data_json(url: str) -> JSON:
    r = session.get(url.rstrip("/") + "/data.json", timeout=20)
    if r.status_code == 429:
        time.sleep(10)
        r = session.get(url.rstrip("/") + "/data.json", timeout=20)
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


def cover_file(url: str | None) -> Path | None:
    """Downloads a cover into the cache and returns its path."""
    if not url:
        return None
    name = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()
    if f := next(COVERS.glob(name + ".*"), None):
        return f
    try:
        r = session.get(url, timeout=20)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"! cover {url}: {e}", file=sys.stderr)
        return None
    ext = mimetypes.guess_extension(r.headers.get("content-type", "").split(";")[0]) or ".jpg"
    COVERS.mkdir(parents=True, exist_ok=True)
    f = COVERS / (name + ext)
    f.write_bytes(r.content)
    return f


def image_viewer() -> list[str] | None:
    """imgcat/icat command for the current terminal, if stdout is one."""
    if not sys.stdout.isatty():
        return None
    if os.environ.get("TERM_PROGRAM") == "WezTerm" and shutil.which("wezterm"):
        return ["wezterm", "imgcat", "--height", "8"]
    if shutil.which("chafa"):
        return ["chafa", "--size", "x8"]
    return None


def fmt(h: Hit) -> str:
    return (f"-{h.rate}%  {h.title}: {h.price} (was {h.orig}) "
            f"until {h.end}\n      [{h.cols}] {h.url}")


def build_mail(hits: list[Hit], to: str, frm: str) -> EmailMessage:
    msg = EmailMessage(policy=policy.default.clone(cte_type="7bit"))
    msg["To"], msg["From"], msg["Subject"] = to, frm, "itch.io sales"
    msg.set_content("\n".join(fmt(h) for h in hits))

    rows, images = [], []
    for h in hits:
        img = ""
        if h.img:
            cid = make_msgid()
            images.append((cid, h.img))
            img = f'<img src="cid:{cid[1:-1]}" width="157" alt="">'
        esc = html.escape
        rows.append(
            f'<tr><td style="padding:6px">{img}</td><td style="padding:6px">'
            f'<b>-{h.rate}%</b> <a href="{esc(h.url)}">{esc(h.title)}</a>: '
            f'{esc(h.price)} (was {esc(h.orig)})<br>until {esc(h.end)}<br>'
            f'<small>[{esc(h.cols)}]</small></td></tr>')
    msg.add_alternative(f"<table>{''.join(rows)}</table>", subtype="html")

    page = msg.get_body(("html",))
    if page is None:
        raise RuntimeError("HTML body missing")
    for cid, path in images:
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        page.add_related(path.read_bytes(), *mime.split("/"), cid=cid)
    return msg


def unchanged_since_last_run(hits: list[Hit]) -> bool:
    """Compares the sales with the previous run and stores the new state."""
    state = sorted([h.url, h.rate, h.price, h.end] for h in hits)
    try:
        same = json.loads(STATE.read_text()) == state
    except (OSError, ValueError):
        same = False
    # limitation: state is saved before the mail is sent; a failed delivery
    # is not retried until the sales change again.
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state))
    return same


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", nargs="*", default=[],
                    help="Additional collection IDs (including other users')")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--no-images", action="store_true",
                    help="no cover images in the terminal")
    ap.add_argument("--mail", action="store_true",
                    help="print a complete email instead of text; "
                         "prints nothing if there are no sales")
    ap.add_argument("--only-changed", action="store_true",
                    help="print nothing if the sales are unchanged since "
                         "the previous --only-changed run")
    a = ap.parse_args()

    key = os.environ.get("ITCH_API_KEY")
    if not key:
        ap.error("Please set ITCH_API_KEY.")

    cols = {str(c["id"]): c["title"] for c in my_collections(key)}
    for cid in a.extra:
        cols.setdefault(str(cid), f"Collection {cid}")

    games: dict[str, tuple[str, list[str]]] = {}
    covers: dict[str, str | None] = {}
    for cid, title in cols.items():
        try:
            for g in collection_games(key, cid):
                url = g.get("url")
                if url:
                    games.setdefault(url, (g.get("title", url), []))[1].append(title)
                    covers[url] = g.get("still_cover_url") or g.get("cover_url")
        except requests.HTTPError as e:
            print(f"! Collection {cid} ({title}): {e}", file=sys.stderr)

    print(f"{len(cols)} collections, {len(games)} unique games", file=sys.stderr)

    cache: dict[str, JSON] = {} if a.no_cache else load_cache()
    now = time.time()
    hits: list[Hit] = []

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
                hits.append(Hit(
                    title=data.get("title", title),
                    price=data.get("price", "?"),
                    orig=data.get("original_price", "?"),
                    rate=sale["rate"],
                    end=sale.get("end_date", "?"),
                    cols=", ".join(in_cols),
                    url=url,
                    cover=covers.get(url) or data.get("cover_image"),
                ))
    finally:
        save_cache(cache)

    hits.sort(key=lambda h: -h.rate)
    if a.only_changed and unchanged_since_last_run(hits):
        return
    if not hits:
        if not a.mail:
            print("Nothing on sale right now.")
        return

    viewer = None if a.no_images or a.mail else image_viewer()
    if a.mail or viewer:
        for h in hits:
            h.img = cover_file(h.cover)

    if a.mail:
        to, frm = os.environ.get("MAIL_TO"), os.environ.get("MAIL_FROM")
        if not (to and frm):
            sys.exit("Please set MAIL_TO and MAIL_FROM.")
        sys.stdout.buffer.write(build_mail(hits, to, frm).as_bytes())
        return

    for h in hits:
        if viewer and h.img:
            sys.stdout.flush()
            subprocess.run([*viewer, str(h.img)], check=False)
        print(fmt(h))


if __name__ == "__main__":
    main()
