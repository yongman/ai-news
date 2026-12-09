#!/usr/bin/env python3
"""Check rendered Markdown, navigation, subpath links, archives, and RSS."""

import argparse
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

from sync_news_to_hugo import HEADING, ROOT, convert, date_for, plain_text, prose_lines, slug_for


class PageParser(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.hrefs = []
        self.canonical = ""
        self.dates = []
        self.links = []
        self.counts = Counter()
        self.content_counts = Counter()
        self.content_hrefs = []
        self.content_text = []
        self.headings = []
        self.heading = None
        self.content_depth = 0
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.counts[tag] += 1
        if tag == "div":
            if self.content_depth:
                self.content_depth += 1
            elif "article-content" in (attrs.get("class") or "").split():
                self.content_depth = 1
        if self.content_depth:
            self.content_counts[tag] += 1
            if tag == "a":
                self.content_hrefs.append(attrs.get("href"))
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading = (tag, [])
        if tag in ("a", "link") and "href" in attrs:
            self.hrefs.append(attrs["href"])
        if tag == "a":
            self.links.append((attrs.get("rel"), attrs.get("href")))
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs["href"]
        if tag == "time":
            self.dates.append(attrs.get("datetime"))

    def handle_data(self, data):
        if self.heading:
            self.heading[1].append(data)
        if self.content_depth:
            self.content_text.append(data)

    def handle_endtag(self, tag):
        if tag == "div" and self.content_depth:
            self.content_depth -= 1
        if self.heading and tag == self.heading[0]:
            self.headings.append((tag, "".join(self.heading[1])))
            self.heading = None


def verify(public):
    home = PageParser((public / "index.html").read_text(encoding="utf-8"))
    base = urlsplit(home.canonical)
    assert base.scheme in ("https", "http") and base.netloc, "Missing canonical URL"
    base_path = unquote(base.path).rstrip("/") + "/"
    sources = sorted(
        (ROOT / "news").glob("*.md"),
        key=lambda path: (date_for(path), slug_for(path)),
        reverse=True,
    )
    expected_dates = [date_for(path).strftime("%Y-%m-%d") for path in sources]
    assert home.dates == expected_dates, f"Homepage dates: {home.dates}"
    archive_path = public / "posts" / "index.html"
    archive = PageParser(archive_path.read_text(encoding="utf-8"))
    assert archive.dates == expected_dates, "Archive does not match the homepage"
    pages = [(home, base_path), (archive, base_path + "posts/")]
    for index, path in enumerate(sources):
        slug = slug_for(path)
        post_url = f"{base_path}posts/{slug}/"
        assert unquote(post_url) in [unquote(href) for href in home.hrefs], post_url
        built_source = (public / "posts" / slug / "index.html").read_text(encoding="utf-8")
        parsed = PageParser(built_source)
        assert parsed.counts["h1"] == 1, f"{slug}: duplicate or missing H1"
        assert parsed.content_counts["p"] > 0, f"{slug}: missing rendered Markdown"
        original = path.read_text(encoding="utf-8-sig")
        expected_headings = []
        removed_h1 = False
        for _, line in prose_lines(original.splitlines()):
            heading = HEADING.match(line)
            if not heading:
                continue
            if heading[1] == "#" and not removed_h1:
                removed_h1 = True
                continue
            expected_headings.append(("h" + str(len(heading[1])), plain_text(heading[2])))
        assert parsed.headings[1:] == expected_headings, f"{slug}: changed section headings"
        expected_links = re.findall(r"\[[^]]+\]\(((?:[^()]|\([^()]*\))*)\)", original)
        assert parsed.content_hrefs == expected_links, f"{slug}: changed Markdown links"
        if re.search(r"^>\s", original, re.M):
            assert parsed.content_counts["blockquote"], f"{slug}: missing rendered blockquote"
        if re.search(r"^\d+\.\s", original, re.M):
            assert parsed.content_counts["ol"], f"{slug}: missing ordered lists"
        if re.search(r"^\s+-\s", original, re.M):
            assert parsed.content_counts["ul"], f"{slug}: missing nested lists"
        if "**" in original:
            assert parsed.content_counts["strong"], f"{slug}: missing labels"
        if "\n---\n" in original:
            assert parsed.content_counts["hr"] and parsed.content_counts["em"], f"{slug}: missing disclaimer"
        assert parsed.dates == [date_for(path).strftime("%Y-%m-%d")], f"{slug}: wrong date"
        _, content = convert(path)
        body = content.split("---\n", 2)[2]
        first_prose = next(
            (plain_text(line) for line in body.splitlines()
             if line.strip() and not line.startswith(("#", ">", " ", "-", "*", "```"))),
            "",
        )
        normalized_text = " ".join("".join(parsed.content_text).split())
        assert first_prose[:40] in normalized_text, f"{slug}: missing article text"
        newer = f"{base_path}posts/{slug_for(sources[index - 1])}/" if index else None
        older = f"{base_path}posts/{slug_for(sources[index + 1])}/" if index + 1 < len(sources) else None
        for relation, expected in (("next", newer), ("prev", older)):
            actual = [unquote(href) for rel, href in parsed.links if rel == relation]
            assert actual == ([expected] if expected else []), f"{slug}: {relation} navigation"
        pages.append((parsed, post_url))

    for page, current_url in pages:
        for href in page.hrefs:
            resolved = urlsplit(urljoin(home.canonical, urljoin(current_url, href)))
            if resolved.netloc != base.netloc or resolved.scheme not in ("https", "http"):
                continue
            link_path = unquote(resolved.path)
            assert link_path.startswith(base_path), f"Link escaped base path: {href}"
            local = public / link_path[len(base_path):]
            if link_path.endswith("/"):
                local /= "index.html"
            assert local.is_file(), f"Broken internal link: {href}"

    for feed in (public / "index.xml", public / "posts" / "index.xml"):
        items = ET.parse(feed).findall("./channel/item")
        assert len(items) == len(sources), f"{feed}: wrong RSS item count"
        for item, source in zip(items, sources):
            expected = urljoin(home.canonical, f"posts/{slug_for(source)}/")
            assert unquote(item.findtext("link")) == expected, f"{feed}: wrong RSS order"
    print(f"Verified {len(sources)} Markdown posts, homepage, archive, RSS, and internal links")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, default=ROOT / "public")
    args = parser.parse_args()
    verify(args.public)


if __name__ == "__main__":
    main()
