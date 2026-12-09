#!/usr/bin/env python3
"""Add Hugo metadata to daily Markdown without changing the original news files."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import shutil
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
SHANGHAI = timezone(timedelta(hours=8))
SUMMARY_LIMIT = 180
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
BLOCK = re.compile(r"^ {0,3}(?:>|#{1,6}\s|[-+*]\s|\d+[.)]\s|(?:[-*_]\s*){3,}$|\[[^]]+\]:)")


def plain_text(markdown):
    text = re.sub(r"!?\[([^]]+)\]\((?:[^()]|\([^()]*\))*\)", r"\1", markdown)
    text = re.sub(r"\[([^]]+)\]\[[^]]*\]", r"\1", text)
    text = re.sub(r"<(https?://[^>]+)>", r"\1", text)
    text = re.sub(r"<[^>]*>", "", text)
    text = re.sub(r"`+([^`]+)`+", r"\1", text)
    for marker in ("**", "__", "~~"):
        text = re.sub(re.escape(marker) + r"(.+?)" + re.escape(marker), r"\1", text)
    text = re.sub(r"(?<!\w)([*_])(.+?)\1(?!\w)", r"\2", text)
    text = re.sub(r"\\([\\`*{}\[\]()#+.!_>-])", r"\1", text)
    return " ".join(unescape(text).split())


def prose_lines(lines):
    """Exclude fenced code from metadata extraction, preserving source indexes."""
    fence = None
    for index, line in enumerate(lines):
        match = FENCE.match(line)
        if match:
            marker = match[1]
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
            yield index, ""
        else:
            yield index, line if fence is None and not line.startswith(("    ", "\t")) else ""


def first_paragraph(lines):
    paragraph = []
    for line in lines:
        stripped = line.strip()
        if not stripped or BLOCK.match(line):
            if paragraph:
                break
            continue
        paragraph.append(stripped)
    return plain_text(" ".join(paragraph))


def description_for(lines):
    visible = list(prose_lines(lines))
    summary_lines = []
    in_summary = False
    for _, line in visible:
        heading = HEADING.match(line)
        if heading:
            if in_summary:
                break
            in_summary = heading[1] == "##" and plain_text(heading[2]) == "今日要点"
            continue
        if in_summary:
            summary_lines.append(line)
    summary = first_paragraph(summary_lines) or first_paragraph(line for _, line in visible)
    return summary if len(summary) <= SUMMARY_LIMIT else summary[:SUMMARY_LIMIT - 1].rstrip() + "…"


def slug_for(path):
    stem = unicodedata.normalize("NFKC", path.stem).lower()
    slug = re.sub(r"[^\w-]+", "-", stem).strip("-_")
    # Hugo treats index and _index specially; these must remain regular posts.
    if slug == "index":
        slug = "post-index"
    return slug or "post-" + sha256(path.name.encode("utf-8")).hexdigest()[:10]


def date_for(path):
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", path.stem)
    if match:
        try:
            return datetime.strptime(match[1], "%Y-%m-%d").replace(hour=6, tzinfo=SHANGHAI)
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, SHANGHAI)
    except (OSError, OverflowError, ValueError):
        return datetime(1970, 1, 1, hour=6, tzinfo=SHANGHAI)


def convert(path):
    lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    if not any(line.strip() for line in lines):
        raise ValueError(f"{path.name}: empty Markdown document")
    title, title_index = path.stem, None
    for index, line in prose_lines(lines):
        heading = HEADING.match(line)
        if heading and heading[1] == "#":
            title, title_index = plain_text(heading[2]), index
            break
    body = "".join(line for index, line in enumerate(lines) if index != title_index).strip()
    if not body:
        raise ValueError(f"{path.name}: no content after the title")
    slug = slug_for(path)
    metadata = {
        "title": title,
        "description": description_for(lines),
        "date": date_for(path).isoformat(),
        "slug": slug,
        "draft": False,
    }
    # JSON strings are valid YAML quoted scalars, including newlines and quotes.
    front_matter = "\n".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)}"
        for key, value in metadata.items()
    )
    return slug, f"---\n{front_matter}\n---\n{body}\n"


def sync(source_dir=ROOT / "news", output_dir=ROOT / "content" / "posts"):
    source_dir, output_dir = Path(source_dir).resolve(), Path(output_dir).resolve()
    if not source_dir.is_dir():
        raise ValueError(f"Source directory does not exist: {source_dir}")
    if output_dir == source_dir or output_dir in source_dir.parents:
        raise ValueError("Output directory must not contain the source directory")
    generated = {}
    for path in sorted(source_dir.glob("*.md")):
        slug, content = convert(path)
        if slug in generated:
            raise ValueError(f"Duplicate output slug {slug!r}: rename {path.name}")
        generated[slug] = content
    if not generated:
        raise ValueError(f"No Markdown documents found in {source_dir}")
    # Validate all input before replacing this dedicated generated directory.
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    for slug, content in generated.items():
        (output_dir / f"{slug}.md").write_text(content, encoding="utf-8")
    return len(generated)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "news")
    parser.add_argument("--output", type=Path, default=ROOT / "content" / "posts")
    args = parser.parse_args()
    try:
        count = sync(args.source, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"News sync failed: {error}\n")
    print(f"Generated {count} Hugo posts in {args.output}")


if __name__ == "__main__":
    main()
