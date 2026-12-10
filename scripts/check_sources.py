#!/usr/bin/env python3
"""Check registered public source snapshots for review."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DOMAINS = ("hust.edu.cn", "mcm.edu.cn", "cmathc.org.cn", "fltrp.com", "china-cssc.org")
MAX_BYTES = 32 * 1024 * 1024


def public_source(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (parts.scheme == "https" and parts.username is None and parts.port in (None, 443)
                and any(host == domain or host.endswith("." + domain) for domain in PUBLIC_DOMAINS))
    except ValueError:
        return False


class PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_source(newurl):
            raise HTTPError(req.full_url, code, "Redirect to an unregistered domain", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignore = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignore += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.ignore:
            self.ignore -= 1

    def handle_data(self, data):
        if not self.ignore and data.strip():
            self.parts.append(" ".join(data.split()))


def registered_sources(editions, colleges):
    links = set()
    for name in editions:
        edition = ROOT / "data/competitions" / f"{name}.json"
        if edition.parent.resolve() != ROOT / "data/competitions":
            raise ValueError(f"Invalid competition edition: {name}")
        links.update(source["url"] for source in json.loads(edition.read_text(encoding="utf-8"))["sources"])
    for name in colleges:
        source_file = ROOT / "data/hust" / name / "sources.json"
        if source_file.parent.parent.resolve() != ROOT / "data/hust":
            raise ValueError(f"Invalid college: {name}")
        material = json.loads(source_file.read_text(encoding="utf-8"))
        links.update(source["url"] for source in material.get("sources", []) if source.get("url"))
        links.update(record["source_url"] for record in material.get("files", []) if record.get("source_url"))
    return sorted(links)


def check(url, previous):
    if not public_source(url):
        return {"url": url, "status": "manual_review"}
    headers = {"Accept": "text/html,application/pdf,application/octet-stream"}
    for key, name in (("etag", "If-None-Match"), ("lastModified", "If-Modified-Since")):
        if key in previous:
            headers[name] = previous[key]
    try:
        with build_opener(PublicRedirect).open(Request(url, headers=headers), timeout=10) as response:
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                return {"url": url, "status": "manual_review", "reason": "file too large"}
            content_type = response.headers.get_content_type()
            if content_type == "text/html":
                parser = VisibleText()
                parser.feed(body.decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
                body = "\n".join(parser.parts).encode()
            sha = hashlib.sha256(body).hexdigest()
            info = {"sha256": sha, "contentType": content_type}
            for key, name in (("etag", "ETag"), ("lastModified", "Last-Modified")):
                if response.headers.get(name):
                    info[key] = response.headers[name]
            status = "baseline" if not previous else "unchanged" if previous.get("sha256") == sha else "changed"
            return {"url": url, "status": status, "snapshot": info}
    except HTTPError as error:
        if error.code == 304:
            return {"url": url, "status": "unchanged"}
        return {"url": url, "status": "failed", "reason": f"HTTP {error.code}"}
    except (URLError, TimeoutError, LookupError) as error:
        return {"url": url, "status": "failed", "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", action="append", default=[])
    parser.add_argument("--college", action="append", default=[])
    parser.add_argument("--state", type=Path, required=True, help="Path to a local JSON snapshot")
    args = parser.parse_args()
    if not (args.edition or args.college):
        parser.error("select at least one edition or college")
    links = registered_sources(args.edition, args.college)
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.is_file() else {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda url: check(url, state.get(url, {})), links))
    for result in results:
        if "snapshot" in result:
            state[result["url"]] = result["snapshot"]
    temp = args.state.with_suffix(args.state.suffix + ".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(args.state)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 1 if any(result["status"] == "failed" for result in results) else 0


if __name__ == "__main__":
    sys.exit(main())
