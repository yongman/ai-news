import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sync_news_to_hugo import (
    ROOT, SUMMARY_LIMIT, convert, date_for, description_for, slug_for, sync,
)


def unpack(content):
    _, front_matter, body = content.split("---\n", 2)
    metadata = {}
    for line in front_matter.splitlines():
        key, value = line.split(": ", 1)
        metadata[key] = json.loads(value)
    return metadata, body


class SyncTests(unittest.TestCase):
    def test_repository_structures_and_summary(self):
        for name, markers, expected in (
            ("2026-12-05.md", ("## 头条", "### [", "   - "), "阿里千问团队发布"),
            ("2026-12-09.md", ("## 今日要点", "1. **产品", "\n---\n", "*摘要依据"),
             "Google 将 Nano Banana 3"),
        ):
            with self.subTest(name=name):
                path = ROOT / "news" / name
                original = path.read_bytes()
                slug, content = convert(path)
                metadata, body = unpack(content)
                self.assertEqual(slug, path.stem)
                self.assertEqual(metadata["title"], f"AI 每日资讯 · {path.stem}")
                self.assertEqual(metadata["date"], f"{path.stem}T06:00:00+08:00")
                self.assertTrue(metadata["description"].startswith(expected))
                self.assertNotIn("\n# ", "\n" + body)
                self.assertTrue(body.startswith(markers[0]))
                for marker in markers:
                    self.assertIn(marker, body)
                self.assertEqual(path.read_bytes(), original)

    def test_special_characters_and_plain_text_summary(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "2026-12-09.md"
            path.write_text(
                '# 中文 "quotes": A & B \\ path\n\n> Ignore source\n\n'
                "## 今日要点\n\n**Bold** and [linked](https://example.com/a_(b)) "
                "`code` &amp; *emphasis*.\nContinuation.\n\nSecond paragraph.",
                encoding="utf-8",
            )
            _, content = convert(path)
            metadata, body = unpack(content)
            self.assertEqual(metadata["title"], '中文 "quotes": A & B \\ path')
            self.assertEqual(
                metadata["description"], "Bold and linked code & emphasis. Continuation."
            )
            self.assertTrue(body.startswith("> Ignore source\n\n"))
            self.assertIn("**Bold** and [linked]", body)

    def test_summary_priority_fallback_and_length_limit(self):
        self.assertEqual(
            description_for(["Intro\n", "\n", "## 今日要点\n", "\n", "Preferred\n"]),
            "Preferred",
        )
        self.assertEqual(
            description_for(["# Title\n", "> Source\n", "\n", "## Headline\n",
                             "### [Headline](https://example.com)\n", "\n",
                             "Actual paragraph.\n"]),
            "Actual paragraph.",
        )
        self.assertEqual(
            description_for(["## 今日要点\n", "\n", "## Other\n", "Fallback\n"]), "Fallback"
        )
        summary = description_for(["字" * 300])
        self.assertEqual(len(summary), SUMMARY_LIMIT)
        self.assertTrue(summary.endswith("…"))

    def test_code_headings_are_not_metadata_and_fallback_title(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "special report.md"
            source = "```md\n# Fake title\n```\n\n> Source\n\nReal paragraph.\n"
            path.write_text(source, encoding="utf-8")
            slug, content = convert(path)
            metadata, body = unpack(content)
            self.assertEqual(slug, "special-report")
            self.assertEqual(metadata["title"], path.stem)
            self.assertEqual(metadata["description"], "Real paragraph.")
            self.assertEqual(body, source)

    def test_first_real_h1_removed_and_bom_crlf_handled(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "2026-12-09.md"
            path.write_bytes(
                '\ufeff# First title ###\r\n\r\nParagraph.\r\n\r\n# Second title\r\n'.encode()
            )
            _, content = convert(path)
            metadata, body = unpack(content)
            self.assertEqual(metadata["title"], "First title")
            self.assertNotIn("# First title", body)
            self.assertIn("# Second title", body)

    def test_filename_date_precedes_mtime_and_invalid_date_falls_back(self):
        with TemporaryDirectory() as directory:
            for name in ("2026-12-05.md", "2026-02-30.md", "report.md"):
                path = Path(directory) / name
                path.touch()
                os.utime(path, (0, 0))
                expected = (
                    "2026-12-05T06:00:00+08:00"
                    if name == "2026-12-05.md" else "1970-01-01T08:00:00+08:00"
                )
                self.assertEqual(date_for(path).isoformat(), expected)
        with patch.object(Path, "stat", side_effect=OSError):
            self.assertEqual(date_for(Path("report.md")).isoformat(),
                             "1970-01-01T06:00:00+08:00")

    def test_slugs_handle_reserved_unicode_and_empty_names(self):
        self.assertEqual(slug_for(Path("_index.md")), "post-index")
        self.assertEqual(slug_for(Path("INDEX.md")), "post-index")
        self.assertEqual(slug_for(Path("中文 简报.md")), "中文-简报")
        self.assertEqual(slug_for(Path("A report!.md")), "a-report")
        self.assertTrue(slug_for(Path("!!!.md")).startswith("post-"))

    def test_sync_is_idempotent_and_removes_deleted_posts(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "news", Path(directory) / "posts"
            source.mkdir()
            for name in ("2026-12-05.md", "2026-12-09.md"):
                (source / name).write_text("# Title\n\nBody\n", encoding="utf-8")
            self.assertEqual(sync(source, output), 2)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            (output / "stale.md").touch()
            sync(source, output)
            self.assertEqual(
                before, {path.name: path.read_bytes() for path in output.iterdir()}
            )
            (source / "2026-12-05.md").unlink()
            sync(source, output)
            self.assertFalse((output / "2026-12-05.md").exists())

    def test_errors_leave_previous_generated_content_intact(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "news", Path(directory) / "posts"
            source.mkdir()
            output.mkdir()
            sentinel = output / "previous.md"
            sentinel.write_text("Previous build", encoding="utf-8")
            for name in ("A B.md", "a-b.md"):
                (source / name).write_text("# Title\n\nBody", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate output slug"):
                sync(source, output)
            self.assertTrue(sentinel.exists())
            (source / "a-b.md").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empty Markdown"):
                sync(source, output)
            self.assertTrue(sentinel.exists())

    def test_empty_or_unsafe_source_fails_before_cleanup(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "news"
            source.mkdir()
            with self.assertRaisesRegex(ValueError, "No Markdown"):
                sync(source, Path(directory) / "posts")
            with self.assertRaisesRegex(ValueError, "must not contain"):
                sync(source, directory)
            with self.assertRaisesRegex(ValueError, "does not exist"):
                sync(source / "missing", Path(directory) / "posts")
            (source / "title-only.md").write_text("# Title\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no content"):
                sync(source, Path(directory) / "posts")


if __name__ == "__main__":
    unittest.main()
