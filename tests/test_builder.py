import unittest
import os
import tempfile
import json
import time
from build import SiteBuilder, BuildConfig, FeedFetcher, sync_source_mtime

class TestSiteBuilder(unittest.TestCase):
    def setUp(self):
        self.builder = SiteBuilder()

    def test_convert_markdown_to_html_basic(self):
        md = "# Hello World\n\nThis is a **test**."
        html = self.builder._convert_markdown_to_html(md)
        self.assertIn("<h1>Hello World</h1>", html)
        self.assertIn("<strong>test</strong>", html)

    def test_convert_markdown_to_html_image_png_to_jpg(self):
        md = "![Diagram](/static/images/portfolio-images/screenshot.png)"
        html = self.builder._convert_markdown_to_html(md)
        self.assertIn("/static/images/portfolio-images/screenshot.jpg", html)
        self.assertNotIn("/static/images/portfolio-images/screenshot.png", html)

    def test_remap_image_to_jpg(self):
        self.assertEqual(SiteBuilder._remap_image_to_jpg("images/photo.png"), "images/photo.jpg")
        self.assertEqual(SiteBuilder._remap_image_to_jpg("images/photo.jpeg"), "images/photo.jpg")
        self.assertEqual(SiteBuilder._remap_image_to_jpg("images/photo.jpg"), "images/photo.jpg")
        self.assertEqual(SiteBuilder._remap_image_to_jpg(""), "")
        self.assertIsNone(SiteBuilder._remap_image_to_jpg(None))

    def test_calculate_canonical_urls(self):
        # Index URLs
        res_en_index = SiteBuilder._calculate_canonical_urls('index.html', 'en')
        self.assertEqual(res_en_index['canonical_url'], f"{BuildConfig.BASE_SITE_URL}/")
        self.assertEqual(res_en_index['canonical_en_url'], f"{BuildConfig.BASE_SITE_URL}/")
        self.assertEqual(res_en_index['canonical_tr_url'], f"{BuildConfig.BASE_SITE_URL}/tr/")

        res_tr_index = SiteBuilder._calculate_canonical_urls('index.html', 'tr')
        self.assertEqual(res_tr_index['canonical_url'], f"{BuildConfig.BASE_SITE_URL}/tr/")

        # Subpage URLs
        res_en_sub = SiteBuilder._calculate_canonical_urls('about.html', 'en')
        self.assertEqual(res_en_sub['canonical_url'], f"{BuildConfig.BASE_SITE_URL}/about.html")
        self.assertEqual(res_en_sub['canonical_tr_url'], f"{BuildConfig.BASE_SITE_URL}/tr/about.html")

    def test_sync_source_mtime(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as src, tempfile.NamedTemporaryFile("w", delete=False) as target:
            src_path = src.name
            target_path = target.name

        try:
            # Set target to past
            past_time = time.time() - 1000
            os.utime(target_path, (past_time, past_time))
            # Touch src
            src_mtime = os.path.getmtime(src_path)
            
            sync_source_mtime(target_path, src_path)
            new_target_mtime = os.path.getmtime(target_path)
            self.assertEqual(int(new_target_mtime), int(src_mtime))
        finally:
            if os.path.exists(src_path):
                os.remove(src_path)
            if os.path.exists(target_path):
                os.remove(target_path)

    def test_read_json_file_existing_and_missing(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tmp:
            json.dump({"test_key": "test_val"}, tmp)
            tmp_path = tmp.name

        try:
            data = self.builder._read_json_file(tmp_path)
            self.assertEqual(data, {"test_key": "test_val"})

            missing_data = self.builder._read_json_file("/non/existent/path/fake.json")
            self.assertIsNone(missing_data)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_read_md_file_existing_and_missing(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as tmp:
            tmp.write("# Content Sample")
            tmp_path = tmp.name

        try:
            content = self.builder._read_md_file(tmp_path)
            self.assertEqual(content, "# Content Sample")

            missing_content = self.builder._read_md_file("/non/existent/path/fake.md")
            self.assertEqual(missing_content, "")
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_compute_asset_version_deterministic_and_content_based(self):
        self.assertEqual(SiteBuilder._compute_asset_version("/non/existent/path"), "1")

        with tempfile.TemporaryDirectory() as tmpdir:
            js_file = os.path.join(tmpdir, "main.js")
            util_file = os.path.join(tmpdir, "utils.js")
            with open(js_file, "w", encoding="utf-8") as f:
                f.write("console.log('v1');")
            with open(util_file, "w", encoding="utf-8") as f:
                f.write("export const x = 1;")

            v1 = SiteBuilder._compute_asset_version(tmpdir)
            self.assertEqual(len(v1), 8)
            self.assertEqual(v1, SiteBuilder._compute_asset_version(tmpdir))

            # Touching mtime without changing content should keep the version unchanged
            future_time = time.time() + 500
            os.utime(js_file, (future_time, future_time))
            self.assertEqual(v1, SiteBuilder._compute_asset_version(tmpdir))

            # Modifying any file inside the directory should change the version
            with open(util_file, "w", encoding="utf-8") as f:
                f.write("export const x = 2;")
            v2 = SiteBuilder._compute_asset_version(tmpdir)
            self.assertNotEqual(v1, v2)

    def test_responsive_overflow_guards(self):
        sample_links = [
            {
                "platform": f"Platform {i}",
                "url": f"https://example.com/{i}",
                "svgPath": "M0 0h24v24H0z",
                "svgCircle": False,
            }
            for i in range(8)
        ]
        social_links = {"email": "very.long.email.address@example.com", "links": sample_links}
        base_context = {
            "lang": "en",
            "lang_prefix": "",
            "t": {"download_cv": "Download CV", "recent_works": "Recent Works", "latest_articles": "Latest Articles", "recent_publications": "Recent Publications", "view_all": "View all", "read_more": "Read more"},
            "seo": {},
            "socialLinks": social_links,
            "current_page": "index.html",
            "canonical_url": "https://n4yuc4.github.io/",
            "canonical_en_url": "https://n4yuc4.github.io/",
            "canonical_tr_url": "https://n4yuc4.github.io/tr/",
            "canonical_x_default_url": "https://n4yuc4.github.io/",
            "js_version": "test",
            "css_version": "test",
            "has_code": False,
        }

        home_html = self.builder.env.get_template("home.html").render({
            **base_context,
            "about": {
                "title": "About Me",
                "profileImageUrl": "images/profile.jpg",
                "content": "Hello world",
                "paragraphs": ["Hello world"],
            },
            "portfolio": [],
            "posts": [],
            "publications": [],
        })
        self.assertIn('class="social-links-row"', home_html)
        self.assertNotIn("cdn.tailwindcss.com", home_html)
        self.assertNotIn("font-awesome", home_html)
        self.assertNotIn("highlight.js", home_html)
        self.assertEqual(home_html.count("<h1"), 1)

        about_html = self.builder.env.get_template("about.html").render({
            **base_context,
            "data": {
                "title": "About Me",
                "profileImageUrl": "images/profile.jpg",
                "content": "Hello world",
                "paragraphs": ["Hello world"],
            },
        })
        self.assertIn('class="social-links-row"', about_html)
        self.assertEqual(about_html.count("<h1"), 1)

        contact_html = self.builder.env.get_template("contact.html").render({
            **base_context,
            "data": {"title": "Contact", "introText": "Say hi", "otherContactMethodsTitle": "Other"},
        })
        self.assertIn("contact-email-link", contact_html)
        self.assertNotIn('target="_blank" class="contact-email-link"', contact_html)
        self.assertNotIn('href="mailto:very.long.email.address@example.com" target="_blank"', contact_html)
        self.assertIn("<h2", contact_html)
        self.assertLess(contact_html.index("<h2"), contact_html.index("<h3") if "<h3" in contact_html else len(contact_html))

        portfolio_html = self.builder.env.get_template("portfolio.html").render({
            **base_context,
            "items": [
                {
                    "title": "Sample Project",
                    "slug": "sample",
                    "date": "2026",
                    "imageUrl": "images/portfolio-images/sample.jpg",
                    "description": "Desc",
                    "tags": ["Python"],
                    "links": [],
                }
            ],
            "all_tags": ["Python"],
        })
        self.assertIn("<h2", portfolio_html)
        self.assertNotIn("<h3", portfolio_html)

        publications_html = self.builder.env.get_template("publications.html").render({
            **base_context,
            "items": [
                {
                    "title": "Sample Paper",
                    "authors": "Author A",
                    "year": "2026",
                    "journal": "Journal",
                    "abstract": "Abstract",
                    "link": "https://example.com/paper",
                }
            ],
        })
        self.assertIn("<h2", publications_html)
        self.assertNotIn("<h3", publications_html)
        self.assertIn('rel="noopener noreferrer"', publications_html)

        css_path = os.path.join(BuildConfig.STATIC_DIR, "css", "style.css")
        with open(css_path, "r", encoding="utf-8") as f:
            css_content = f.read()
        self.assertEqual(css_content.count("!important"), 0)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css_content)
        self.assertIn("100dvh", css_content)
        self.assertNotIn("#000000", css_content)
        self.assertNotIn("flex-wrap: balance", css_content)
        inline_code_block = css_content.split(".prose code:not(pre code)", 1)[1].split("}", 1)[0]
        self.assertIn("overflow-wrap: anywhere", inline_code_block)
        self.assertNotIn("box-decoration-break: clone", inline_code_block)
        code_pseudo_block = css_content.split(".prose code::before,", 1)[1].split("}", 1)[0]
        self.assertIn("content: none", code_pseudo_block)

    def test_normalize_detail_headings_and_fenced_langs(self):
        md = "# Duplicate Title\n\n## Section\n\n```python\ndef hi():\n    return 1\n```\n\n```\n[A] -> [B]\n```"
        raw_html = self.builder._convert_markdown_to_html(md)
        self.assertIn('data-lang="python"', raw_html)
        normalized = SiteBuilder._normalize_detail_headings(raw_html)
        self.assertNotIn("<h1", normalized)
        self.assertIn("<h2>Section</h2>", normalized)

        md_two_h1 = "# Main\n\n# Second\n\nBody"
        norm_two = SiteBuilder._normalize_detail_headings(self.builder._convert_markdown_to_html(md_two_h1))
        self.assertNotIn("<h1", norm_two)
        self.assertIn("<h2>Second</h2>", norm_two)

    def test_clean_summary_text_preserves_block_spacing(self):
        raw = "<h4>Tabular Data</h4><p>While Deep Learning grabs   all the headlines.</p>"
        cleaned = FeedFetcher._clean_summary_text(raw)
        self.assertEqual(cleaned, "Tabular Data While Deep Learning grabs all the headlines.")

    def test_prepare_detail_content_toc_ids_table_wrap_and_dedupe_hero(self):
        md = (
            "# Title\n\n"
            "![Hero](/static/images/portfolio-images/sample.jpg)\n\n"
            "## Mimari & Çözüm\n\n"
            "### Alt Bölüm\n\n"
            "| A | B |\n|---|---|\n| 1 | 2 |\n"
        )
        raw_html = self.builder._convert_markdown_to_html(md)
        processed, toc = SiteBuilder._prepare_detail_content(
            raw_html,
            hero_image_url="images/portfolio-images/sample.jpg",
        )
        self.assertNotIn("<h1", processed)
        self.assertNotIn("sample.jpg", processed)
        self.assertIn('class="table-scroll"', processed)
        self.assertEqual(len(toc), 2)
        self.assertEqual(toc[0]["id"], "mimari-cozum")
        self.assertEqual(toc[0]["level"], 2)
        self.assertEqual(toc[1]["id"], "alt-bolum")
        self.assertEqual(toc[1]["level"], 3)

if __name__ == '__main__':
    unittest.main()
