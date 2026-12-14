"""Smoke and integration tests for ats_sim."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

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


class TestNativeExtractors(unittest.TestCase):
    """Verify Poppler, PyMuPDF, pdfminer.six, PDF structure, and unified runner."""

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_poppler_extracts_layout_grid_and_bbox_blocks_en(self):
        from ats_sim.extractors.poppler import extract_poppler

        pdf_path = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        results = extract_poppler(pdf_path)

        self.assertEqual(
            set(results.keys()),
            {"pdftotext_default", "pdftotext_layout", "pdftotext_raw", "pdftotext_bbox"},
        )
        for key, res in results.items():
            self.assertEqual(res.status, "OK", msg=f"{key} error: {res.error}")
            self.assertTrue(res.lines, msg=f"{key} produced empty lines")
            self.assertIn("Nazmi Yücel Çan", res.raw_text)

        layout_lines = results["pdftotext_layout"].raw_text.splitlines()
        self.assertTrue(
            any(
                "Programming Languages" in line and "ML & AI Frameworks" in line
                for line in layout_lines
            ),
            "Expected Programming Languages and ML & AI Frameworks on the same layout line",
        )

        bbox_res = results["pdftotext_bbox"]
        self.assertTrue(bbox_res.blocks)
        kinds = {block["kind"] for block in bbox_res.blocks}
        self.assertEqual(kinds, {"line", "word"})
        first_block = bbox_res.blocks[0]
        for field_name in ("page", "x0", "y0", "x1", "y1", "text", "kind"):
            self.assertIn(field_name, first_block)

        pdfinfo = bbox_res.metadata.get("pdfinfo", {})
        pdffonts = bbox_res.metadata.get("pdffonts", [])
        self.assertEqual(pdfinfo.get("Tagged"), "yes")
        self.assertGreaterEqual(len(pdffonts), 1)
        self.assertTrue(any(f["encoding"] == "Identity-H" for f in pdffonts))
        self.assertTrue(all(f["emb"] and f["sub"] for f in pdffonts))

    def test_pymupdf_and_pdfminer_extract_tr_turkish_and_links(self):
        from ats_sim.extractors.mupdf_pdfminer import extract_mupdf_pdfminer

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        tr_pdf = DEFAULT_BLOG_ROOT / "docs/tr/Nazmi-Yucel-Can_CV_TR.pdf"

        en_results = extract_mupdf_pdfminer(en_pdf)
        self.assertEqual(set(en_results.keys()), {"pymupdf_blocks", "pdfminer_default"})
        for key, res in en_results.items():
            self.assertEqual(res.status, "OK", msg=f"{key} error: {res.error}")

        pymupdf_res = en_results["pymupdf_blocks"]
        self.assertTrue(pymupdf_res.blocks)
        self.assertTrue(pymupdf_res.blocks[0].get("spans"))
        first_span = pymupdf_res.blocks[0]["spans"][0]
        self.assertIn("font", first_span)
        self.assertIn("size", first_span)

        # Compiled WeasyPrint PDF only emits an /Annot URI for the non-flex publication link;
        # flex-wrapped header/project <a> elements lack PDF link annotations.
        uris = {link["uri"] for link in pymupdf_res.links}
        self.assertIn("https://doi.org/10.31202/ecjse.1747013", uris)
        self.assertEqual(len(pymupdf_res.links), 1)

        tr_results = extract_mupdf_pdfminer(tr_pdf)
        pdfminer_tr = tr_results["pdfminer_default"]
        self.assertEqual(pdfminer_tr.status, "OK", msg=pdfminer_tr.error)
        self.assertIn("EĞİTİM BİLGİLERİ", pdfminer_tr.raw_text)
        self.assertIn("Çan", pdfminer_tr.raw_text)

    def test_pymupdf_extracts_multiple_uri_schemes_on_annotated_pdf(self):
        import pymupdf

        from ats_sim.extractors.mupdf_pdfminer import extract_mupdf_pdfminer

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "multi_links.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            rect_git = pymupdf.Rect(72, 72, 200, 90)
            rect_mail = pymupdf.Rect(72, 100, 260, 118)
            page.insert_textbox(rect_git, "[GitHub]")
            page.insert_textbox(rect_mail, "yucelcan028@gmail.com")
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": rect_git,
                    "uri": "https://github.com/N4YuC4/DocNeedle",
                }
            )
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": rect_mail,
                    "uri": "mailto:yucelcan028@gmail.com",
                }
            )
            doc.save(str(pdf_path))
            doc.close()

            results = extract_mupdf_pdfminer(pdf_path)
            links = results["pymupdf_blocks"].links
            uris = {item["uri"] for item in links}
            self.assertIn("https://github.com/N4YuC4/DocNeedle", uris)
            self.assertIn("mailto:yucelcan028@gmail.com", uris)

    def test_pdf_structure_inspects_tags_fonts_and_images(self):
        from ats_sim.extractors.structure import extract_pdf_structure

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        res = extract_pdf_structure(en_pdf)

        self.assertEqual(res.engine, "pdf_structure")
        self.assertEqual(res.status, "OK", msg=res.error)
        self.assertIs(res.tags.get("tagged"), True)
        self.assertGreater(res.tags.get("node_count", 0), 0)
        self.assertEqual(res.tags.get("tag_counts", {}).get("H1"), 1)
        self.assertGreaterEqual(res.tags.get("tag_counts", {}).get("H2", 0), 1)
        self.assertGreaterEqual(res.metadata.get("font_count", 0), 1)
        self.assertEqual(res.metadata.get("image_count"), 0)
        self.assertGreater(res.metadata.get("text_char_count", 0), 1000)
        self.assertTrue(res.metadata.get("has_identity_h"))

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_run_all_extractors_returns_all_11_engines_with_no_java(self):
        from ats_sim.extractors import run_all_extractors

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        results = run_all_extractors(en_pdf, no_java=True, skip_download=True)

        expected_keys = {
            "pdfbox_raw",
            "pdfbox_sorted",
            "tika_text",
            "tika_xml",
            "pdftotext_default",
            "pdftotext_layout",
            "pdftotext_raw",
            "pdftotext_bbox",
            "pymupdf_blocks",
            "pdfminer_default",
            "pdf_structure",
        }
        self.assertEqual(set(results.keys()), expected_keys)
        for java_key in ("pdfbox_raw", "pdfbox_sorted", "tika_text", "tika_xml"):
            self.assertEqual(results[java_key].status, "SKIPPED")
        for native_key in expected_keys - {"pdfbox_raw", "pdfbox_sorted", "tika_text", "tika_xml"}:
            self.assertEqual(results[native_key].status, "OK", msg=f"{native_key}: {results[native_key].error}")

    def test_missing_pdf_returns_error_results(self):
        from ats_sim.extractors.mupdf_pdfminer import extract_mupdf_pdfminer
        from ats_sim.extractors.poppler import extract_poppler
        from ats_sim.extractors.structure import extract_pdf_structure

        missing = Path("/nonexistent/does_not_exist_cv.pdf")
        for res in extract_poppler(missing).values():
            self.assertEqual(res.status, "ERROR")
            self.assertTrue(res.error)
        for res in extract_mupdf_pdfminer(missing).values():
            self.assertEqual(res.status, "ERROR")
            self.assertTrue(res.error)
        struct_res = extract_pdf_structure(missing)
        self.assertEqual(struct_res.status, "ERROR")
        self.assertTrue(struct_res.error)

    def test_poppler_skipped_when_binary_missing(self):
        from ats_sim.extractors.poppler import extract_poppler

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        with patch("ats_sim.extractors.poppler.shutil.which", return_value=None):
            results = extract_poppler(en_pdf)

        self.assertEqual(len(results), 4)
        for res in results.values():
            self.assertEqual(res.status, "SKIPPED")

    def test_parse_pdffonts_handles_shifted_long_font_name(self):
        from ats_sim.extractors.poppler import parse_pdffonts

        sample = (
            "name                                 type              encoding         emb sub uni object ID\n"
            "------------------------------------ ----------------- ---------------- --- --- --- ---------\n"
            "AAAAAA+VeryLongCustomFontNameThatExceeds36Chars  CID TrueType      Identity-H       yes yes yes     42  0\n"
            "SDLPBP+Nimbus-Sans                   CID Type 0C (OT)  Identity-H       yes yes no      30  0\n"
        )
        fonts = parse_pdffonts(sample)
        self.assertEqual(len(fonts), 2)
        self.assertEqual(fonts[0]["name"], "AAAAAA+VeryLongCustomFontNameThatExceeds36Chars")
        self.assertEqual(fonts[0]["type"], "CID TrueType")
        self.assertTrue(fonts[0]["emb"] and fonts[0]["sub"] and fonts[0]["uni"])
        self.assertEqual(fonts[1]["type"], "CID Type 0C (OT)")
        self.assertFalse(fonts[1]["uni"])

    def test_pdf_structure_detects_untagged_pdf_with_image(self):
        import pymupdf

        from ats_sim.extractors.structure import extract_pdf_structure

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "untagged_image.pdf"
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 12, 12), 0)
            pix.clear_with(200)
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_image(pymupdf.Rect(50, 50, 110, 110), pixmap=pix)
            doc.save(str(pdf_path))
            doc.close()

            res = extract_pdf_structure(pdf_path)
            self.assertEqual(res.status, "OK", msg=res.error)
            self.assertIs(res.tags.get("tagged"), False)
            self.assertEqual(res.tags.get("node_count"), 0)
            self.assertEqual(res.metadata.get("image_count"), 1)
            self.assertTrue(res.metadata.get("is_scanned_like"))

    def test_pdf_structure_counts_jpx_smask_and_form_images_without_pillow(self):
        import pypdf
        from pypdf.generic import (
            DecodedStreamObject,
            DictionaryObject,
            NameObject,
            NumberObject,
        )

        from ats_sim.extractors.structure import extract_pdf_structure

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "jpx_smask_form.pdf"
            writer = pypdf.PdfWriter()
            page = writer.add_blank_page(width=300, height=300)

            smask = DecodedStreamObject()
            smask.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(2),
                    NameObject("/Height"): NumberObject(2),
                    NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                }
            )
            smask.set_data(b"\xff\xff\xff\xff")
            smask_ref = writer._add_object(smask)

            jpx_img = DecodedStreamObject()
            jpx_img.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(2),
                    NameObject("/Height"): NumberObject(2),
                    NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                    NameObject("/Filter"): NameObject("/JPXDecode"),
                    NameObject("/SMask"): smask_ref,
                }
            )
            jpx_img.set_data(b"\x00\x00\x00\x0cjP  ")
            jpx_ref = writer._add_object(jpx_img)

            nested_img = DecodedStreamObject()
            nested_img.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(2),
                    NameObject("/Height"): NumberObject(2),
                    NameObject("/ColorSpace"): NameObject("/Indexed"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                    NameObject("/Filter"): NameObject("/CCITTFaxDecode"),
                }
            )
            nested_img.set_data(b"\x00\x00")
            nested_img_ref = writer._add_object(nested_img)

            form_xobj = DecodedStreamObject()
            form_xobj.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Form"),
                    NameObject("/Resources"): DictionaryObject(
                        {
                            NameObject("/XObject"): DictionaryObject(
                                {NameObject("/NestedIm"): nested_img_ref}
                            )
                        }
                    ),
                }
            )
            form_xobj.set_data(b"")
            form_ref = writer._add_object(form_xobj)

            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/XObject"): DictionaryObject(
                        {
                            NameObject("/ImJpx"): jpx_ref,
                            NameObject("/ImJpxAlias"): jpx_ref,
                            NameObject("/FormWithImg"): form_ref,
                        }
                    )
                }
            )

            with pdf_path.open("wb") as handle:
                writer.write(handle)

            with patch.object(
                pypdf._page.PageObject,
                "images",
                new_callable=PropertyMock,
                side_effect=AssertionError("page.images must not be accessed"),
            ):
                res = extract_pdf_structure(pdf_path)

            self.assertEqual(res.status, "OK", msg=res.error)
            self.assertEqual(res.metadata.get("image_count"), 2)
            self.assertTrue(res.metadata.get("is_scanned_like"))


if __name__ == "__main__":
    unittest.main()
