"""Smoke and integration tests for ats_sim."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ats_sim
from ats_sim import DEFAULT_BLOG_ROOT


class TestPackageSetup(unittest.TestCase):
    """Verify package exports and environment configuration."""

    def test_package_importable(self):
        self.assertTrue(hasattr(ats_sim, "DEFAULT_BLOG_ROOT"))
        self.assertTrue(ats_sim.DEFAULT_BLOG_ROOT.exists())
        self.assertEqual(
            ats_sim.DEFAULT_RERANKER_MODEL,
            "Qwen/Qwen3-Reranker-0.6B",
        )


class TestJarManagerAndPdfBoxTika(unittest.TestCase):
    """Verify SHA-512 JAR verification, offline skip behavior, and Java extractors."""

    def test_default_cache_dir_resolves_under_ats_sim_repo(self):
        from ats_sim.jar_manager import DEFAULT_CACHE_DIR

        expected = Path(__file__).resolve().parent.parent / ".cache" / "ats_jars"
        self.assertEqual(DEFAULT_CACHE_DIR, expected)

    def test_verify_sha512_rejects_corrupted_jar(self):
        from ats_sim.jar_manager import JAR_SPECS, ensure_jars, verify_sha512

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            corrupted = tmp_path / "pdfbox-app-3.0.8.jar"
            corrupted.write_bytes(b"bad bytes")

            with self.assertRaises(ValueError):
                verify_sha512(corrupted, JAR_SPECS["pdfbox"]["sha512"])

            with self.assertRaises(ValueError):
                ensure_jars(tmp_path, skip_download=True)

    def test_download_rejects_bad_sha512_without_committing_jar(self):
        from ats_sim.jar_manager import ensure_jars

        class _FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size=1024):
                yield b"corrupted download payload"

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with patch(
                "ats_sim.jar_manager.requests.get",
                return_value=_FakeResponse(),
            ):
                with self.assertRaises(ValueError):
                    ensure_jars(tmp_path, skip_download=False)
            self.assertEqual(list(tmp_path.iterdir()), [])

    def test_skip_download_missing_jar_returns_none(self):
        from ats_sim.jar_manager import ensure_jars

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ats_sim.jar_manager.requests.get") as mock_get:
                jars = ensure_jars(Path(tmpdir), skip_download=True)
                mock_get.assert_not_called()
            self.assertEqual(jars, {"pdfbox": None, "tika": None})

    def test_no_java_returns_skipped_results(self):
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.extractors.pdfbox_tika import extract_pdfbox_tika

        pdf_path = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        with patch("ats_sim.jar_manager.requests.get") as mock_get:
            results = extract_pdfbox_tika(pdf_path, no_java=True)
            mock_get.assert_not_called()

        self.assertEqual(
            set(results.keys()),
            {"pdfbox_raw", "pdfbox_sorted", "tika_text", "tika_xml"},
        )
        for engine, res in results.items():
            self.assertIsInstance(res, ExtractionResult)
            self.assertEqual(res.engine, engine)
            self.assertEqual(res.status, "SKIPPED")
            self.assertEqual(res.raw_text, "")
            self.assertEqual(res.lines, [])

    @unittest.skipUnless(shutil.which("java") is not None, "Java runtime not available")
    def test_real_pdfbox_and_tika_extract_en_pdf(self):
        from ats_sim.extractors.pdfbox_tika import extract_pdfbox_tika
        from ats_sim.jar_manager import DEFAULT_CACHE_DIR

        pdf_path = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        results = extract_pdfbox_tika(pdf_path)

        self.assertTrue((DEFAULT_CACHE_DIR / "pdfbox-app-3.0.8.jar").is_file())
        self.assertTrue((DEFAULT_CACHE_DIR / "tika-app-3.4.0.jar").is_file())

        for key in ("pdfbox_raw", "pdfbox_sorted", "tika_text", "tika_xml"):
            self.assertEqual(results[key].status, "OK", msg=f"{key} error: {results[key].error}")
            self.assertTrue(results[key].lines, msg=f"{key} produced empty lines")

        self.assertIn("Nazmi", results["pdfbox_raw"].raw_text)
        self.assertIn("Nazmi", results["pdfbox_sorted"].raw_text)
        self.assertTrue(results["pdfbox_raw"].lines[0].startswith("Nazmi"))
        self.assertTrue(results["pdfbox_sorted"].lines[0].startswith("Nazmi"))
        self.assertIn("Nazmi", results["tika_text"].raw_text)
        self.assertIn("<html", results["tika_xml"].raw_text.lower())
        self.assertIn("<body", results["tika_xml"].raw_text.lower())
        self.assertIn("<html", results["tika_xml"].metadata.get("xhtml", "").lower())
        joined_xml_lines = "\n".join(results["tika_xml"].lines)
        self.assertIn("Nazmi", joined_xml_lines)
        self.assertNotIn("<html", joined_xml_lines.lower())


if __name__ == "__main__":
    unittest.main()
