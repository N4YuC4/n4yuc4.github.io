"""Smoke and integration tests for ats_sim."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

import ats_sim
from ats_sim import DEFAULT_BLOG_ROOT


def _build_legacy_defect_pdf(pdf_path: Path, lang: str = "en") -> Path:
    """Create a synthetic PDF reproducing legacy multi-column, footer-bleed, and pill-link defects."""
    import html as _html
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    if lang == "tr":
        rows = [
            (40, 30, 565, "Nazmi Yücel Çan"),
            (40, 48, 565, "Junior Makine Öğrenimi Mühendisi • Türkiye"),
            (40, 66, 200, "yucelcan028@gmail.com"),
            (220, 66, 365, "linkedin.com/in/n4yuc4"),
            (380, 66, 565, "github.com/N4YuC4"),
            (40, 90, 565, "TEKNİK PROFİL"),
            (40, 108, 565, "PyTorch, ONNX Runtime ve Docker ile uç yapay zeka geliştiricisi."),
            (40, 132, 565, "YETENEKLER"),
            (40, 150, 195, "Programlama Dilleri"),
            (210, 150, 380, "ML & Yapay Zeka Kütüphaneleri"),
            (390, 150, 565, "Araçlar & Dağıtım"),
            (40, 168, 195, "Python, SQL"),
            (210, 168, 380, "PyTorch, ONNX Runtime"),
            (390, 168, 565, "Docker, Git"),
            (40, 188, 565, "Dil Bilgisi: Türkçe (Anadil), İngilizce (İleri-Orta Seviye)"),
            (40, 212, 565, "PROJELER"),
            (40, 230, 565, "DocNeedle — Şema Tabanlı Belge Veri Çıkarma Sistemi [GitHub]"),
            (40, 254, 565, "EĞİTİM BİLGİLERİ"),
            (40, 272, 565, "Bilişim Sistemleri ve Teknolojileri - Lisans — Burdur Mehmet Akif Ersoy Üniversitesi (GNO: 3.17/4.00)"),
            (40, 294, 565, "Nazmi Yücel Çan – CV"),
            (40, 312, 565, "09/2022 – 06/2026"),
        ]
    else:
        rows = [
            (40, 30, 565, "Nazmi Yücel Çan"),
            (40, 48, 565, "Junior Machine Learning Engineer • Türkiye"),
            (40, 66, 200, "yucelcan028@gmail.com"),
            (220, 66, 365, "linkedin.com/in/n4yuc4"),
            (380, 66, 565, "github.com/N4YuC4"),
            (40, 90, 565, "TECHNICAL PROFILE"),
            (40, 108, 565, "Applied ML engineer working with PyTorch, ONNX Runtime, and Docker."),
            (40, 132, 565, "SKILLS"),
            (40, 150, 195, "Programming Languages"),
            (210, 150, 380, "ML & AI Frameworks"),
            (390, 150, 565, "Tools & Deployment"),
            (40, 168, 195, "Python, SQL"),
            (210, 168, 380, "PyTorch, ONNX Runtime"),
            (390, 168, 565, "Docker, Git"),
            (40, 188, 565, "Languages: Turkish (Native), English (Upper-Intermediate)"),
            (40, 212, 565, "PROJECTS"),
            (40, 230, 565, "DocNeedle — Schema-Guided Local Document Information Extraction Engine [GitHub]"),
            (40, 254, 565, "EDUCATION"),
            (40, 272, 565, "Bachelor of Science in Information Systems and Technologies — Burdur Mehmet Akif Ersoy University (GPA: 3.17/4.00)"),
            (40, 294, 565, "Nazmi Yücel Çan – CV"),
            (40, 312, 565, "09/2022 – 06/2026"),
        ]
    for x0, y0, x1, txt in rows:
        page.insert_htmlbox(
            (x0, y0, x1, y0 + 22),
            f"<span>{_html.escape(txt)}</span>",
            css="* { font-family: sans-serif; font-size: 8.5pt; margin: 0; }",
        )
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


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
            any("Programming Languages" in line and "ML & AI Frameworks" not in line for line in layout_lines),
            "Expected Programming Languages on its own single-column line",
        )
        self.assertTrue(
            any("ML & AI Frameworks" in line for line in layout_lines),
            "Expected ML & AI Frameworks in pdftotext_layout output",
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

        # Clean single-column WeasyPrint build preserves all 12 clickable /Annot URIs.
        uris = {link["uri"] for link in pymupdf_res.links}
        self.assertIn("https://doi.org/10.31202/ecjse.1747013", uris)
        self.assertIn("https://github.com/N4YuC4/DocNeedle", uris)
        self.assertEqual(len(uris), 12)
        self.assertEqual(len(pymupdf_res.links), 12)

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


class TestGroundTruthAndIntegrity(unittest.TestCase):
    """Verify canonical GroundTruthCV loader, Turkish normalization, and PDF integrity analyzer."""

    def test_load_ground_truth_en_and_tr(self):
        import json

        from ats_sim.ground_truth import GroundTruthCV, load_ground_truth

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)

        for gt in (gt_en, gt_tr):
            self.assertIsInstance(gt, GroundTruthCV)
            self.assertEqual(gt.full_name, "Nazmi Yücel Çan")
            self.assertEqual(gt.email, "yucelcan028@gmail.com")
            self.assertEqual(len(gt.projects), 4)
            self.assertTrue(any("El-Cezeri" in pub.get("journal", "") for pub in gt.publications))
            self.assertTrue(gt.expected_ordered_anchors)
            self.assertTrue(gt.canonical_tokens)

        en_titles = [p["title"] for p in gt_en.projects]
        self.assertIn("DocNeedle — Schema-Guided Local Document Information Extraction Engine", en_titles)
        self.assertIn("mT5 Bidirectional EN-TR Machine Translation (ONNX INT8 & ORT Mobile)", en_titles)
        self.assertIn("Zettelkasten AI Notes (Pupilica AI Hackathon — Top 10 Finalist)", en_titles)
        self.assertIn("Arduino PC System Monitor", en_titles)

        tr_titles = [p["title"] for p in gt_tr.projects]
        self.assertIn("DocNeedle — Şema Tabanlı Belge Veri Çıkarma Sistemi", tr_titles)
        self.assertIn("mT5 Çift Yönlü EN-TR Makine Çevirisi (ONNX INT8 & ORT Mobile)", tr_titles)
        self.assertIn(
            "Zettelkasten Yapay Zeka Notları (Pupilica Yapay Zeka Hackathonu — İlk 10 Finalist)",
            tr_titles,
        )
        self.assertIn("Arduino PC System Monitor", tr_titles)

        for expected_url in (
            "https://github.com/N4YuC4/DocNeedle",
            "https://huggingface.co/spaces/N4YuC4/docneedle",
            "https://www.kaggle.com/code/n4yuc4/t5-model-based-machine-translation",
            "https://github.com/N4YuC4/ZettelKasten-AI-Notes",
            "https://github.com/N4YuC4/Arduino-PC-System-Monitor",
            "https://doi.org/10.31202/ecjse.1747013",
            "mailto:yucelcan028@gmail.com",
        ):
            self.assertIn(expected_url, gt_en.expected_urls)
            self.assertIn(expected_url, gt_tr.expected_urls)

        self.assertEqual(gt_en.expected_headings.get("education"), "Education")
        self.assertEqual(gt_tr.expected_headings.get("education"), "Eğitim Bilgileri")
        self.assertNotIn("references", gt_en.expected_headings)

        with self.assertRaises(ValueError):
            load_ground_truth("fr", DEFAULT_BLOG_ROOT)

        # Verify multi-bullet list project descriptions render cleanly without Python repr artifacts
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_blog = Path(tmpdir)
            shutil.copytree(DEFAULT_BLOG_ROOT / "data", tmp_blog / "data")
            cv_path = tmp_blog / "data" / "cvData.json"
            cv_payload = json.loads(cv_path.read_text(encoding="utf-8"))
            cv_payload["projects"][0]["description"] = [
                "First bullet with FastAPI and Docker.",
                "Second bullet with pytest CI/CD.",
            ]
            cv_path.write_text(json.dumps(cv_payload, ensure_ascii=False), encoding="utf-8")
            gt_list = load_ground_truth("en", tmp_blog)
            self.assertIn("First bullet with FastAPI and Docker.", gt_list.canonical_text)
            self.assertIn("Second bullet with pytest CI/CD.", gt_list.canonical_text)
            self.assertNotIn("['First bullet", gt_list.canonical_text)
            self.assertNotIn("']", gt_list.canonical_text)

        # Verify build.py fallback to portfolioItems.json when cvData lacks explicit projects
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_blog = Path(tmpdir)
            shutil.copytree(DEFAULT_BLOG_ROOT / "data", tmp_blog / "data")
            cv_file = tmp_blog / "data" / "cvData.json"
            cv_payload = json.loads(cv_file.read_text(encoding="utf-8"))
            cv_payload.pop("projects", None)
            cv_file.write_text(json.dumps(cv_payload, ensure_ascii=False), encoding="utf-8")

            gt_fallback = load_ground_truth("en", tmp_blog)
            self.assertEqual(len(gt_fallback.projects), 5)
            self.assertTrue(
                any("Apple Detection" in p["title"] for p in gt_fallback.projects)
            )

    def test_normalize_text_turkish_and_ligatures(self):
        from ats_sim.analyzers.integrity import (
            detect_ligature_and_encoding_corruptions,
            normalize_text,
        )

        normalized_edu = normalize_text("EĞİTİM BİLGİLERİ", "tr")
        self.assertEqual(normalized_edu, "eğitim bilgileri")
        self.assertNotIn("i\u0307", normalized_edu)

        normalized_tr = normalize_text("TEKNİK PROFİL — İŞLENMİŞ IŞIK", "tr")
        self.assertEqual(normalized_tr, "teknik profil — işlenmiş ışık")

        self.assertEqual(normalize_text("INFORMATION", "en"), "information")
        self.assertEqual(normalize_text("staﬃng", "en"), "staffing")

        corruptions = detect_ligature_and_encoding_corruptions("staﬃng Ã§ \ufffd")
        self.assertIn("ﬃ", corruptions)
        self.assertIn("Ã§", corruptions)
        self.assertIn("\ufffd", corruptions)

    def test_integrity_catches_synthetic_defects(self):
        from ats_sim.analyzers.integrity import analyze_extraction_integrity, normalize_text
        from ats_sim.extractors.base import ExtractionResult, skipped_result
        from ats_sim.ground_truth import load_ground_truth

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)

        normalized_edu = normalize_text("EĞİTİM BİLGİLERİ", "tr")
        self.assertEqual(normalized_edu, "eğitim bilgileri")
        self.assertNotIn("i\u0307", normalized_edu)

        synth_layout = ExtractionResult(
            engine="pdftotext_layout",
            status="OK",
            raw_text=(
                "Nazmi Yücel Çan\n"
                "TECHNICAL PROFILE\n"
                "Junior Machine Learning Engineer\n"
                "SKILLS\n"
                "Python (Advanced)    TensorFlow, PyTorch    Computer Vision\n"
                "PROJECTS\n"
                "DocNeedle — Schema-Guided Local Document Information Extraction Engine [GitHub]\n"
                "staﬃng issue with Ã§ mojibake\n"
            ),
            lines=[
                "Nazmi Yücel Çan",
                "TECHNICAL PROFILE",
                "Junior Machine Learning Engineer",
                "SKILLS",
                "Python (Advanced)    TensorFlow, PyTorch    Computer Vision",
                "PROJECTS",
                "DocNeedle — Schema-Guided Local Document Information Extraction Engine [GitHub]",
                "staﬃng issue with Ã§ mojibake",
            ],
        )

        synth_tr_bleed = ExtractionResult(
            engine="pdftotext_default",
            status="OK",
            raw_text=(
                "Nazmi Yücel Çan\n"
                "EĞİTİM BİLGİLERİ\n"
                "Burdur Mehmet Akif Ersoy Üniversitesi\n"
                "Nazmi Yücel Çan – CV\n"
                "09/2022 – 06/2026\n"
                "ÖZET\n"
                "Model geliştirme ve Edge AI sistemleri\n"
            ),
            lines=[
                "Nazmi Yücel Çan",
                "EĞİTİM BİLGİLERİ",
                "Burdur Mehmet Akif Ersoy Üniversitesi",
                "Nazmi Yücel Çan – CV",
                "09/2022 – 06/2026",
                "ÖZET",
                "Model geliştirme ve Edge AI sistemleri",
            ],
        )

        synth_tr_no_heading_bleed = ExtractionResult(
            engine="pdfminer_default",
            status="OK",
            raw_text=(
                "Burdur Mehmet Akif Ersoy Üniversitesi\n"
                "Nazmi Yücel Çan – CV\n"
                "09/2022 – 06/2026\n"
            ),
            lines=[
                "Burdur Mehmet Akif Ersoy Üniversitesi",
                "Nazmi Yücel Çan – CV",
                "09/2022 – 06/2026",
            ],
        )

        en_reports = analyze_extraction_integrity(
            gt_en,
            {
                "pdftotext_layout": synth_layout,
                "pdfbox_raw": skipped_result("pdfbox_raw", "disabled"),
            },
        )
        layout_report = en_reports["pdftotext_layout"]
        self.assertTrue(layout_report.horizontal_column_merges)
        self.assertIn("ﬃ", layout_report.ligature_or_encoding_corruptions)
        self.assertIn("Ã§", layout_report.ligature_or_encoding_corruptions)
        self.assertIn("https://github.com/N4YuC4/DocNeedle", layout_report.hidden_link_urls)
        self.assertEqual(en_reports["pdfbox_raw"].status, "SKIPPED")
        self.assertEqual(en_reports["pdfbox_raw"].token_recall, 0.0)

        tr_reports = analyze_extraction_integrity(
            gt_tr,
            {
                "pdftotext_default": synth_tr_bleed,
                "pdfminer_default": synth_tr_no_heading_bleed,
            },
        )
        bleed_report = tr_reports["pdftotext_default"]
        self.assertTrue(bleed_report.footer_bleed_events)
        self.assertEqual(bleed_report.footer_bleed_events[0]["section"], "education")
        self.assertGreater(bleed_report.reading_order_inversions, 0)

        no_heading_bleed_report = tr_reports["pdfminer_default"]
        self.assertTrue(no_heading_bleed_report.footer_bleed_events)
        self.assertEqual(no_heading_bleed_report.footer_bleed_events[0]["section"], "education")

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_integrity_detects_real_en_tr_pdf_issues(self):
        from ats_sim.analyzers.integrity import analyze_extraction_integrity
        from ats_sim.extractors import run_all_extractors
        from ats_sim.ground_truth import load_ground_truth

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        tr_pdf = DEFAULT_BLOG_ROOT / "docs/tr/Nazmi-Yucel-Can_CV_TR.pdf"

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)

        en_extractions = run_all_extractors(en_pdf, no_java=True, skip_download=True)
        tr_extractions = run_all_extractors(tr_pdf, no_java=True, skip_download=True)

        en_reports = analyze_extraction_integrity(gt_en, en_extractions)
        tr_reports = analyze_extraction_integrity(gt_tr, tr_extractions)

        # Clean linear EN/TR PDFs should have 0 column merges, 0 footer bleed,
        # 0 reading-order inversions, and all /Annot links visible.
        for reports in (en_reports, tr_reports):
            layout_rep = reports["pdftotext_layout"]
            self.assertEqual(layout_rep.status, "OK")
            self.assertEqual(layout_rep.horizontal_column_merges, [])
            self.assertGreater(layout_rep.token_recall, 0.95)
            self.assertEqual(layout_rep.ligature_or_encoding_corruptions, [])
            self.assertEqual(reports["pymupdf_blocks"].horizontal_column_merges, [])
            self.assertEqual(reports["pdftotext_default"].horizontal_column_merges, [])
            self.assertEqual(reports["pdftotext_default"].footer_bleed_events, [])
            self.assertEqual(reports["pdfminer_default"].reading_order_inversions, 0)

        # Verify IntegrityReport objects serialize cleanly to JSON for downstream reporting
        import json
        from dataclasses import asdict

        json.dumps({eng: asdict(rep) for eng, rep in en_reports.items()}, ensure_ascii=False)
        json.dumps({eng: asdict(rep) for eng, rep in tr_reports.items()}, ensure_ascii=False)

        pymupdf_en = en_reports["pymupdf_blocks"]
        self.assertEqual(pymupdf_en.hidden_link_urls, [])
        self.assertEqual(pymupdf_en.missing_annotation_urls, [])

        # Defect detector verification on real Poppler/PyMuPDF extraction over synthetic legacy defect PDFs
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            defect_en = _build_legacy_defect_pdf(tmp_path / "defect_en.pdf", lang="en")
            defect_tr = _build_legacy_defect_pdf(tmp_path / "defect_tr.pdf", lang="tr")
            def_en_reps = analyze_extraction_integrity(gt_en, run_all_extractors(defect_en, no_java=True, skip_download=True))
            def_tr_reps = analyze_extraction_integrity(gt_tr, run_all_extractors(defect_tr, no_java=True, skip_download=True))
            self.assertTrue(def_en_reps["pdftotext_layout"].horizontal_column_merges)
            self.assertTrue(def_tr_reps["pdftotext_layout"].horizontal_column_merges)
            self.assertTrue(def_tr_reps["pdftotext_default"].footer_bleed_events)
            self.assertEqual(def_tr_reps["pdftotext_default"].footer_bleed_events[0]["section"], "education")
            self.assertIn("https://github.com/N4YuC4/DocNeedle", def_en_reps["pymupdf_blocks"].hidden_link_urls)
            self.assertIn("https://github.com/N4YuC4/DocNeedle", def_en_reps["pymupdf_blocks"].missing_annotation_urls)

    def test_audit_links_handles_uppercase_i_in_turkish_mode(self):
        from dataclasses import replace

        from ats_sim.analyzers.integrity import analyze_extraction_integrity
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.ground_truth import load_ground_truth

        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)
        custom_records = list(gt_tr.expected_link_records) + [
            {"uri": "https://github.com/Org/AI-Tool", "display": "github.com/Org/AI-Tool", "source": "project"}
        ]
        gt_custom = replace(
            gt_tr,
            expected_urls=list(gt_tr.expected_urls) + ["https://github.com/Org/AI-Tool"],
            expected_link_records=custom_records,
        )

        res = ExtractionResult(
            engine="tika_text",
            status="OK",
            raw_text="Nazmi Yücel Çan\nhttps://github.com/Org/AI-Tool\n",
            lines=["Nazmi Yücel Çan", "https://github.com/Org/AI-Tool"],
        )
        rep = analyze_extraction_integrity(gt_custom, {"tika_text": res})["tika_text"]
        self.assertNotIn("https://github.com/Org/AI-Tool", rep.hidden_link_urls)
        ai_audit = next(item for item in rep.link_audit if item["uri"] == "https://github.com/Org/AI-Tool")
        self.assertTrue(ai_audit["in_plain_text"])
        self.assertTrue(ai_audit["exact_uri_in_text"])

    def test_locate_anchor_turkish_embedded_heading_uses_norm_flat_offsets(self):
        from ats_sim.analyzers.integrity import analyze_extraction_integrity, normalize_text
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.ground_truth import load_ground_truth

        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)
        # 1) Lowercase prose mentions "eğitim bilgileri" BEFORE the real uppercase Turkish
        #    embedded heading "EĞİTİM BİLGİLERİ" (which anchor.upper() mangles to "EĞITIM BILGILERI").
        # 2) Heavy whitespace padding before the embedded heading exposes raw-vs-norm_flat offset drift.
        text = (
            "Nazmi Yücel Çan\n"
            "TEKNİK PROFİL\n"
            "Önceki eğitim bilgileri özeti        ve        Edge AI\n"
            "Bölüm:    EĞİTİM BİLGİLERİ    Burdur Mehmet Akif Ersoy Üniversitesi\n"
            "09/2022 – 06/2026\n"
        )
        res = ExtractionResult(
            engine="pdftotext_layout",
            status="OK",
            raw_text=text,
            lines=[ln.rstrip() for ln in text.splitlines() if ln.strip()],
        )
        rep = analyze_extraction_integrity(gt_tr, {"pdftotext_layout": res})["pdftotext_layout"]
        norm_flat = normalize_text(text, "tr")
        edu_pos = rep.anchor_positions["Eğitim Bilgileri"]
        inst_pos = rep.anchor_positions["Burdur Mehmet Akif Ersoy Üniversitesi"]
        self.assertEqual(
            norm_flat[edu_pos : edu_pos + len("eğitim bilgileri")],
            "eğitim bilgileri",
        )
        # Must match the embedded heading AFTER "özeti", NOT the earlier lowercase prose mention.
        self.assertGreater(edu_pos, norm_flat.find("özeti"))
        self.assertLess(edu_pos, inst_pos)
        self.assertEqual(rep.reading_order_inversions, 0)

        # Also check English embedded uppercase heading after whitespace padding returns norm_flat offset.
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        en_text = (
            "Nazmi Yücel Çan\n"
            "TECHNICAL PROFILE\n"
            "Prior experience        with        computer vision\n"
            "Section:   EXPERIENCE   Deep Think Technology\n"
            "02/2026 – 06/2026\n"
        )
        en_res = ExtractionResult(
            engine="pdftotext_layout",
            status="OK",
            raw_text=en_text,
            lines=[ln.rstrip() for ln in en_text.splitlines() if ln.strip()],
        )
        en_rep = analyze_extraction_integrity(gt_en, {"pdftotext_layout": en_res})["pdftotext_layout"]
        en_norm = normalize_text(en_text, "en")
        exp_pos = en_rep.anchor_positions["Experience"]
        self.assertEqual(en_norm[exp_pos : exp_pos + len("experience")], "experience")
        self.assertGreater(exp_pos, en_norm.find("vision"))
        self.assertLess(exp_pos, en_rep.anchor_positions["Deep Think Technology"])
        self.assertEqual(en_rep.reading_order_inversions, 0)

    def test_right_aligned_month_year_and_unmapped_gaps_not_flagged_as_column_merges(self):
        from ats_sim.analyzers.integrity import analyze_extraction_integrity
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.ground_truth import load_ground_truth

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        layout_text = (
            "Nazmi Yücel Çan\n"
            "EXPERIENCE\n"
            "Machine Learning Intern at Deep Think Technology          May 2024 – Present\n"
            "Research Assistant at Vision Lab                        05/2023 – Halen\n"
            "DocNeedle — Schema-Guided Local Document Information Extraction Engine    [GitHub]\n"
            "Generic Left Summary Label                              Right Location Badge\n"
        )
        bbox_blocks = [
            {
                "page": 1,
                "x0": 22.0,
                "y0": 100.0,
                "x1": 240.0,
                "y1": 110.0,
                "text": "Machine Learning Intern at Deep Think Technology",
                "kind": "line",
            },
            {
                "page": 1,
                "x0": 460.0,
                "y0": 100.0,
                "x1": 560.0,
                "y1": 110.0,
                "text": "May 2024 – Present",
                "kind": "line",
            },
            {
                "page": 1,
                "x0": 22.0,
                "y0": 120.0,
                "x1": 200.0,
                "y1": 130.0,
                "text": "Generic Left Summary Label",
                "kind": "line",
            },
            {
                "page": 1,
                "x0": 430.0,
                "y0": 120.0,
                "x1": 560.0,
                "y1": 130.0,
                "text": "Right Location Badge",
                "kind": "line",
            },
        ]
        reports = analyze_extraction_integrity(
            gt_en,
            {
                "pdftotext_layout": ExtractionResult(
                    engine="pdftotext_layout",
                    status="OK",
                    raw_text=layout_text,
                    lines=[ln.rstrip() for ln in layout_text.splitlines() if ln.strip()],
                ),
                "pdftotext_bbox": ExtractionResult(
                    engine="pdftotext_bbox",
                    status="OK",
                    raw_text=layout_text,
                    lines=[ln.rstrip() for ln in layout_text.splitlines() if ln.strip()],
                    blocks=bbox_blocks,
                ),
            },
        )
        self.assertEqual(reports["pdftotext_layout"].horizontal_column_merges, [])
        self.assertEqual(reports["pdftotext_bbox"].horizontal_column_merges, [])

    @unittest.skipUnless(
        shutil.which("java") is not None
        and (Path(__file__).resolve().parent.parent / ".cache" / "ats_jars" / "pdfbox-app-3.0.8.jar").is_file()
        and (Path(__file__).resolve().parent.parent / ".cache" / "ats_jars" / "tika-app-3.4.0.jar").is_file(),
        "Java runtime or cached PDFBox/Tika JARs not available",
    )
    def test_integrity_analyzes_real_java_extractors_on_en_pdf(self):
        from ats_sim.analyzers.integrity import analyze_extraction_integrity
        from ats_sim.extractors.pdfbox_tika import extract_pdfbox_tika
        from ats_sim.ground_truth import load_ground_truth

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        java_extractions = extract_pdfbox_tika(en_pdf, skip_download=True)
        reports = analyze_extraction_integrity(gt_en, java_extractions)

        pdfbox_sorted = reports["pdfbox_sorted"]
        self.assertEqual(pdfbox_sorted.status, "OK")
        self.assertGreater(pdfbox_sorted.token_recall, 0.95)
        self.assertEqual(pdfbox_sorted.reading_order_inversions, 0)
        self.assertEqual(pdfbox_sorted.horizontal_column_merges, [])
        self.assertEqual(pdfbox_sorted.footer_bleed_events, [])
        self.assertEqual(pdfbox_sorted.ligature_or_encoding_corruptions, [])

        tika_xml = reports["tika_xml"]
        self.assertEqual(tika_xml.status, "OK")
        self.assertGreater(tika_xml.token_recall, 0.95)
        self.assertEqual(tika_xml.reading_order_inversions, 0)
        self.assertEqual(tika_xml.horizontal_column_merges, [])
        self.assertEqual(tika_xml.footer_bleed_events, [])
        self.assertEqual(tika_xml.hidden_link_urls, [])
        self.assertEqual(tika_xml.missing_annotation_urls, [])

        tika_text = reports["tika_text"]
        self.assertEqual(tika_text.status, "OK")
        self.assertEqual(tika_text.hidden_link_urls, [])

        # Also verify Java PDFBox & Tika detect column merges / hidden URLs on a legacy defect PDF
        with tempfile.TemporaryDirectory() as tmpdir:
            defect_en = _build_legacy_defect_pdf(Path(tmpdir) / "defect_java_en.pdf", lang="en")
            def_reports = analyze_extraction_integrity(
                gt_en,
                extract_pdfbox_tika(defect_en, skip_download=True),
            )
            self.assertGreaterEqual(len(def_reports["pdfbox_sorted"].horizontal_column_merges), 2)
            self.assertIn("https://github.com/N4YuC4/DocNeedle", def_reports["tika_xml"].hidden_link_urls)
            self.assertIn("https://github.com/N4YuC4/DocNeedle", def_reports["tika_text"].hidden_link_urls)


def _java_jars_ready() -> bool:
    cache_dir = Path(__file__).resolve().parent.parent / ".cache" / "ats_jars"
    return (
        shutil.which("java") is not None
        and (cache_dir / "pdfbox-app-3.0.8.jar").is_file()
        and (cache_dir / "tika-app-3.4.0.jar").is_file()
    )


class TestATSProfiles(unittest.TestCase):
    """Verify 4 real-world ATS behavioral profiles, deterministic field parsers, and isolation."""

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_workday_flags_missing_phone_and_unmapped_headers_on_en_pdf(self):
        from datetime import date

        from ats_sim.analyzers.profiles import ParsedProfileResult, run_ats_profiles
        from ats_sim.extractors import run_all_extractors
        from ats_sim.ground_truth import load_ground_truth

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        extractions = run_all_extractors(
            en_pdf,
            no_java=not _java_jars_ready(),
            skip_download=True,
        )

        profiles = run_ats_profiles(gt_en, extractions, reference_date=date(2026, 12, 14))
        self.assertEqual(
            set(profiles.keys()),
            {
                "workday_taleo_class",
                "tr_kariyer_hrpeak_class",
                "textkernel_lever_class",
                "greenhouse_ashby_class",
            },
        )
        wd = profiles["workday_taleo_class"]
        self.assertIsInstance(wd, ParsedProfileResult)
        self.assertEqual(wd.field_statuses["phone"]["status"], "Dropped")
        self.assertIsNone(wd.fields.get("phone"))
        self.assertEqual(wd.fields.get("experience_months"), 4)
        self.assertEqual(wd.fields["experiences"][0]["company"], "Deep Think Technology")
        self.assertEqual(wd.fields["experiences"][0]["title"], "Machine Learning Intern")
        self.assertEqual(wd.field_statuses["summary"]["status"], "Matched")
        self.assertEqual(wd.field_statuses["skills"]["status"], "Matched")
        self.assertEqual(wd.field_statuses["languages"]["status"], "Matched")
        self.assertEqual(wd.field_statuses["projects"]["status"], "Misclassified")
        self.assertEqual(wd.field_statuses["publications"]["status"], "Misclassified")

        joined_anomalies = "\n".join(wd.anomalies)
        self.assertTrue(
            "PROJECTS" in joined_anomalies and "PUBLICATIONS" in joined_anomalies,
            f"Expected PROJECTS/PUBLICATIONS non-standard header warnings in anomalies, got: {wd.anomalies}",
        )

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_workday_cross_check_on_tr_pdf_drops_turkish_sections(self):
        from datetime import date

        from ats_sim.analyzers.profiles import run_ats_profiles
        from ats_sim.extractors import run_all_extractors
        from ats_sim.ground_truth import load_ground_truth

        tr_pdf = DEFAULT_BLOG_ROOT / "docs/tr/Nazmi-Yucel-Can_CV_TR.pdf"
        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)
        extractions = run_all_extractors(
            tr_pdf,
            no_java=not _java_jars_ready(),
            skip_download=True,
        )

        profiles = run_ats_profiles(gt_tr, extractions, reference_date=date(2026, 12, 14))
        wd = profiles["workday_taleo_class"]
        self.assertEqual(wd.lang, "tr")
        self.assertIn(wd.field_statuses["experience"]["status"], {"Misclassified", "Dropped"})
        self.assertIn(wd.field_statuses["education"]["status"], {"Misclassified", "Dropped"})
        self.assertIn(wd.field_statuses["skills"]["status"], {"Misclassified", "Dropped"})
        self.assertEqual(wd.fields.get("experience_months"), 0)

        joined_anomalies = "\n".join(wd.anomalies)
        self.assertTrue(
            "MESLEKİ DENEYİM" in joined_anomalies or "EĞİTİM BİLGİLERİ" in joined_anomalies,
            f"Expected Turkish heading rejection in anomalies, got: {wd.anomalies}",
        )

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_tr_kariyer_profile_parses_turkish_headings_and_detects_footer_bleed(self):
        from datetime import date

        from ats_sim.analyzers.profiles import run_ats_profiles
        from ats_sim.extractors import run_all_extractors
        from ats_sim.ground_truth import load_ground_truth

        tr_pdf = DEFAULT_BLOG_ROOT / "docs/tr/Nazmi-Yucel-Can_CV_TR.pdf"
        gt_tr = load_ground_truth("tr", DEFAULT_BLOG_ROOT)
        extractions = run_all_extractors(
            tr_pdf,
            no_java=not _java_jars_ready(),
            skip_download=True,
        )

        profiles = run_ats_profiles(gt_tr, extractions, reference_date=date(2026, 12, 14))
        tr_prof = profiles["tr_kariyer_hrpeak_class"]

        self.assertTrue(tr_prof.sections.get("education"))
        edu_text = " ".join(tr_prof.sections["education"])
        self.assertIn("Burdur Mehmet Akif Ersoy Üniversitesi", edu_text)
        self.assertNotIn("i\u0307", tr_prof.recovered_text)

        self.assertEqual(tr_prof.fields["experiences"][0]["company"], "Deep Think Teknoloji")
        self.assertEqual(tr_prof.fields["experiences"][0]["title"], "Makine Öğrenimi Stajyeri")
        self.assertEqual(tr_prof.fields.get("experience_months"), 4)

        self.assertTrue(tr_prof.fields["education"])
        edu_rec = tr_prof.fields["education"][0]
        self.assertEqual(edu_rec["gpa"], "3.17/4.00")
        self.assertIn("09/2022", edu_rec["dates"])
        self.assertIn("06/2026", edu_rec["dates"])

        self.assertEqual(tr_prof.field_statuses["education"]["status"], "Matched")
        self.assertEqual(tr_prof.field_statuses["skills"]["status"], "Matched")
        self.assertNotIn("Nazmi Yücel Çan – CV", "\n".join(tr_prof.anomalies))

        # Verify footer bleed inside TR education is caught on a synthetic footer-interrupted fixture
        with tempfile.TemporaryDirectory() as tmpdir:
            defect_tr = _build_legacy_defect_pdf(Path(tmpdir) / "defect_tr.pdf", lang="tr")
            def_ext = run_all_extractors(defect_tr, no_java=True, skip_download=True)
            def_prof = run_ats_profiles(gt_tr, def_ext, reference_date=date(2026, 12, 14))["tr_kariyer_hrpeak_class"]
            def_anomalies = "\n".join(def_prof.anomalies)
            self.assertIn("Nazmi Yücel Çan – CV", def_anomalies)
            self.assertTrue(
                "education" in def_anomalies.lower() or "eğitim" in def_anomalies.lower(),
                f"Expected footer bleed inside education in anomalies, got: {def_prof.anomalies}",
            )

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_greenhouse_ashby_recovers_embedded_uris(self):
        import pymupdf

        from ats_sim.analyzers.profiles import run_ats_profiles
        from ats_sim.extractors import run_all_extractors
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.extractors.mupdf_pdfminer import extract_mupdf_pdfminer
        from ats_sim.ground_truth import load_ground_truth

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        extractions = run_all_extractors(
            en_pdf,
            no_java=not _java_jars_ready(),
            skip_download=True,
        )

        real_profiles = run_ats_profiles(gt_en, extractions)
        real_gh = real_profiles["greenhouse_ashby_class"]
        real_wd = real_profiles["workday_taleo_class"]

        # (a) On real compiled EN PDF: single-column HTML preserves all 12 /Annot URIs and visible handles
        self.assertEqual(real_gh.field_statuses["links"]["status"], "Matched")
        self.assertEqual(len(real_gh.fields["links"]["annotation_uris"]), 12)
        self.assertIn("doi.org/10.31202/ecjse.1747013 (https://doi.org/10.31202/ecjse.1747013)", real_gh.recovered_text)
        self.assertIn("WikiLinks", real_gh.recovered_text)
        self.assertEqual(real_gh.fields["links"]["unlinked_labels"], [])
        self.assertIn(
            "https://doi.org/10.31202/ecjse.1747013",
            real_gh.fields["links"]["annotation_uris"],
        )
        self.assertIn(
            "https://github.com/N4YuC4/DocNeedle",
            real_gh.fields["links"]["annotation_uris"],
        )
        self.assertTrue(real_gh.fields["publications"])
        self.assertEqual(
            real_gh.fields["publications"][0]["uris"],
            ["https://doi.org/10.31202/ecjse.1747013"],
        )
        self.assertNotIn("https://github.com/N4YuC4/DocNeedle", real_wd.recovered_text)
        self.assertIn("github.com/N4YuC4/DocNeedle", real_wd.recovered_text)

        # Synthetic unlinked [GitHub] pill fixture triggers hidden-label warning in Greenhouse/Ashby
        with tempfile.TemporaryDirectory() as tmpdir_pill:
            pill_pdf = _build_legacy_defect_pdf(Path(tmpdir_pill) / "pill_en.pdf", lang="en")
            pill_ext = run_all_extractors(pill_pdf, no_java=True, skip_download=True)
            pill_gh = run_ats_profiles(gt_en, pill_ext)["greenhouse_ashby_class"]
            self.assertTrue(
                any("[GitHub]" in msg for msg in pill_gh.anomalies),
                f"Expected unlinked [GitHub] label warning in anomalies, got: {pill_gh.anomalies}",
            )

        # (b) On annotated PyMuPDF PDF fixture: Greenhouse/Ashby recovers GitHub + mailto URIs
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "annotated_cv.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_textbox(pymupdf.Rect(40, 20, 320, 44), "Nazmi Yücel Çan", fontsize=11)
            mail_rect = pymupdf.Rect(40, 50, 260, 74)
            page.insert_textbox(mail_rect, "yucelcan028@gmail.com", fontsize=10)
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": mail_rect,
                    "uri": "mailto:yucelcan028@gmail.com",
                }
            )
            page.insert_textbox(pymupdf.Rect(40, 82, 220, 106), "PROJECTS", fontsize=10)
            proj_rect = pymupdf.Rect(40, 110, 380, 134)
            page.insert_textbox(proj_rect, "DocNeedle [GitHub]", fontsize=10)
            page.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": pymupdf.Rect(95, 110, 165, 134),
                    "uri": "https://github.com/N4YuC4/DocNeedle",
                }
            )
            doc.save(str(pdf_path))
            doc.close()

            mupdf_res = extract_mupdf_pdfminer(pdf_path)["pymupdf_blocks"]
            plain_only = ExtractionResult(
                engine="pdfbox_sorted",
                status="OK",
                raw_text=mupdf_res.raw_text,
                lines=list(mupdf_res.lines),
            )
            synth_extractions = {
                "pymupdf_blocks": mupdf_res,
                "pdfbox_sorted": plain_only,
                "pdftotext_default": plain_only,
            }
            synth_profiles = run_ats_profiles(gt_en, synth_extractions)
            synth_gh = synth_profiles["greenhouse_ashby_class"]
            synth_wd = synth_profiles["workday_taleo_class"]

            self.assertIn("[GitHub] (https://github.com/N4YuC4/DocNeedle)", synth_gh.recovered_text)
            self.assertIn("mailto:yucelcan028@gmail.com", synth_gh.recovered_text)
            self.assertIn(
                "https://github.com/N4YuC4/DocNeedle",
                synth_gh.fields["links"]["annotation_uris"],
            )
            self.assertNotIn("https://github.com/N4YuC4/DocNeedle", synth_wd.recovered_text)
            self.assertIn("[GitHub]", synth_wd.recovered_text)

            # (c) Multi-[GitHub] annotated PDF with separate pill lines and out-of-order links
            multi_pdf = Path(tmpdir) / "multi_github_pills.pdf"
            doc2 = pymupdf.open()
            page2 = doc2.new_page()
            page2.insert_textbox(pymupdf.Rect(40, 20, 320, 44), "Nazmi Yücel Çan", fontsize=11)
            page2.insert_textbox(pymupdf.Rect(40, 50, 220, 74), "PROJECTS", fontsize=10)

            page2.insert_textbox(
                pymupdf.Rect(40, 82, 420, 106),
                "DocNeedle — Local Extraction Engine",
                fontsize=10,
            )
            pill1_rect = pymupdf.Rect(40, 108, 120, 132)
            page2.insert_textbox(pill1_rect, "[GitHub]", fontsize=10)

            page2.insert_textbox(
                pymupdf.Rect(40, 150, 420, 174),
                "Arduino PC System Monitor",
                fontsize=10,
            )
            pill2_rect = pymupdf.Rect(40, 176, 120, 200)
            page2.insert_textbox(pill2_rect, "[GitHub]", fontsize=10)

            # Insert Arduino link BEFORE DocNeedle link to test context matching on repeated pills
            page2.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": pill2_rect,
                    "uri": "https://github.com/N4YuC4/Arduino-PC-System-Monitor",
                }
            )
            page2.insert_link(
                {
                    "kind": pymupdf.LINK_URI,
                    "from": pill1_rect,
                    "uri": "https://github.com/N4YuC4/DocNeedle",
                }
            )
            doc2.save(str(multi_pdf))
            doc2.close()

            multi_mupdf = extract_mupdf_pdfminer(multi_pdf)["pymupdf_blocks"]
            multi_profiles = run_ats_profiles(gt_en, {"pymupdf_blocks": multi_mupdf})
            multi_gh = multi_profiles["greenhouse_ashby_class"]
            gh_lines = multi_gh.recovered_text.splitlines()
            docneedle_idx = next(i for i, ln in enumerate(gh_lines) if "DocNeedle" in ln)
            arduino_idx = next(i for i, ln in enumerate(gh_lines) if "Arduino PC System Monitor" in ln)

            self.assertEqual(
                gh_lines[docneedle_idx + 1],
                "[GitHub] (https://github.com/N4YuC4/DocNeedle)",
            )
            self.assertEqual(
                gh_lines[arduino_idx + 1],
                "[GitHub] (https://github.com/N4YuC4/Arduino-PC-System-Monitor)",
            )
            self.assertEqual(multi_gh.fields["links"]["unlinked_labels"], [])

    def test_recovered_text_excludes_unextracted_content(self):
        from dataclasses import asdict
        import json

        from ats_sim.analyzers.profiles import run_ats_profiles
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.ground_truth import load_ground_truth

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        partial_text = (
            "Nazmi Yücel Çan\n"
            "JUNIOR MACHINE LEARNING ENGINEER • Türkiye\n"
            "yucelcan028@gmail.com\n"
            "SUMMARY\n"
            "Machine learning engineer working with PyTorch and Docker.\n"
            "EXPERIENCE\n"
            "Machine Learning Intern at Deep Think Technology 02/2026 – Present\n"
            "• Built YOLOv8-seg vision pipeline.\n"
            "EDUCATION\n"
            "Bachelor of Science in Information Systems — Burdur Mehmet Akif Ersoy University (GPA: 3.17/4.00) 09/2022 – 06/2026\n"
        )
        synth_lines = [ln for ln in partial_text.splitlines() if ln.strip()]
        synth_extractions = {
            engine: ExtractionResult(
                engine=engine,
                status="OK",
                raw_text=partial_text,
                lines=list(synth_lines),
            )
            for engine in (
                "pdfbox_sorted",
                "pdftotext_layout",
                "pdftotext_default",
                "pdfminer_default",
                "tika_xml",
                "pymupdf_blocks",
            )
        }

        profiles = run_ats_profiles(
            gt_en,
            synth_extractions,
            reference_date=__import__("datetime").date(2026, 12, 14),
        )
        for pid, parsed in profiles.items():
            self.assertNotIn("ONNX Runtime", parsed.recovered_text, msg=pid)
            self.assertNotIn("onnx runtime", parsed.recovered_text.lower(), msg=pid)
            self.assertEqual(parsed.fields.get("experience_months"), 10, msg=pid)
            self.assertIsNone(parsed.fields.get("phone"), msg=pid)
            json.dumps(asdict(parsed), ensure_ascii=False)

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_textkernel_lever_maps_projects_publications_and_skills_without_gt_leakage(self):
        from ats_sim.analyzers.profiles import run_ats_profiles
        from ats_sim.extractors import run_all_extractors
        from ats_sim.ground_truth import load_ground_truth

        en_pdf = DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf"
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        extractions = run_all_extractors(
            en_pdf,
            no_java=not _java_jars_ready(),
            skip_download=True,
        )
        profiles = run_ats_profiles(gt_en, extractions)
        tk = profiles["textkernel_lever_class"]

        self.assertEqual(tk.field_statuses["projects"]["status"], "Matched")
        self.assertEqual(tk.field_statuses["publications"]["status"], "Matched")
        self.assertEqual(len(tk.fields["projects"]), 4)
        self.assertEqual(len(tk.fields["publications"]), 1)
        self.assertIn("PyTorch", tk.fields["skill_tokens"])
        self.assertIn("ONNX Runtime", tk.fields["skill_tokens"])
        # ORCID must never be misclassified as a phone number
        self.assertIsNone(tk.fields.get("phone"))
        # Tika trailing PDF outline must not pollute education
        edu_joined = " ".join(tk.sections.get("education", []))
        self.assertNotIn("Technical Profile", edu_joined)

        # Fallback when Java is disabled
        no_java_ext = run_all_extractors(en_pdf, no_java=True, skip_download=True)
        no_java_profiles = run_ats_profiles(gt_en, no_java_ext)
        self.assertEqual(no_java_profiles["textkernel_lever_class"].engine_used, "pdftotext_default")
        self.assertEqual(no_java_profiles["workday_taleo_class"].engine_used, "pdftotext_layout")

    def test_phone_parser_rejects_orcid_and_accepts_real_phone(self):
        from datetime import date

        from ats_sim.analyzers.field_parsers import extract_contact_fields, parse_date_range_months

        lines_with_orcid = [
            "Nazmi Yücel Çan",
            "yucelcan028@gmail.com",
            "orcid.org/0009-0009-5885-7406",
        ]
        contact = extract_contact_fields(lines_with_orcid)
        self.assertEqual(contact["email"], "yucelcan028@gmail.com")
        self.assertIsNone(contact["phone"])

        lines_with_phone = [
            "Nazmi Yücel Çan",
            "yucelcan028@gmail.com | +90 555 123 45 67",
            "orcid.org/0009-0009-5885-7406",
        ]
        contact2 = extract_contact_fields(lines_with_phone)
        self.assertEqual(contact2["phone"], "+90 555 123 45 67")

        self.assertEqual(parse_date_range_months("02/2026", "06/2026", date(2026, 12, 14)), 4)
        self.assertEqual(parse_date_range_months("02/2026", "Devam Ediyor", date(2026, 12, 14)), 10)
        self.assertEqual(parse_date_range_months("May 2025", "Present", date(2026, 12, 14)), 19)

    def test_extract_publications_strips_trailing_punctuation_from_injected_uris(self):
        from ats_sim.analyzers.field_parsers import extract_publications

        pub_lines = [
            "Deep Learning Models Integrating Attention Mechanisms — Nilgün Şengöz, Nazmi Yücel Çan — "
            "El-Cezeri Journal (2026) [Link] (https://doi.org/10.31202/ecjse.1747013)"
        ]
        pubs = extract_publications(pub_lines, parsed_name="Nazmi Yücel Çan")
        self.assertEqual(len(pubs), 1)
        self.assertEqual(pubs[0]["link_labels"], ["[Link]"])
        self.assertEqual(pubs[0]["uris"], ["https://doi.org/10.31202/ecjse.1747013"])
        self.assertNotIn(")", pubs[0]["uris"][0])

        pub_lines_punct = [
            "Paper Title — Author — Journal (2025) (https://example.org/paper/123).,;"
        ]
        pubs_punct = extract_publications(pub_lines_punct)
        self.assertEqual(pubs_punct[0]["uris"], ["https://example.org/paper/123"])


class TestMatchingCorpus(unittest.TestCase):
    """Verify realistic EN/TR JD corpus, separate competing CV pools, and custom --jd loader."""

    def test_builtin_jd_and_pool_counts_and_language_separation(self):
        from ats_sim.matching.corpus import (
            CompetingCV,
            JobPosting,
            get_builtin_jds,
            get_competing_cvs,
        )

        en_jds = get_builtin_jds("en")
        tr_jds = get_builtin_jds("tr")
        self.assertEqual(len(en_jds), 6)
        self.assertEqual(len(tr_jds), 4)

        self.assertEqual(
            [jd.title for jd in en_jds],
            [
                "Junior ML Engineer - Backend/Serving",
                "NLP & LLM Engineer",
                "Computer Vision / Edge AI Engineer",
                "Applied AI Research Engineer - New Grad",
                "MLOps & Cloud AI Engineer",
                "Graduate Software & AI Engineer",
            ],
        )
        self.assertEqual(
            [jd.title for jd in tr_jds],
            [
                "Junior Yapay Zeka / ML Mühendisi",
                "NLP & LLM Geliştirici",
                "Bilgisayarlı Görü Mühendisi",
                "Savunma / Endüstriyel Gömülü AI Mühendisi",
            ],
        )

        for expected_lang, jds in (("en", en_jds), ("tr", tr_jds)):
            ids = [jd.jd_id for jd in jds]
            self.assertEqual(len(ids), len(set(ids)))
            for jd in jds:
                self.assertIsInstance(jd, JobPosting)
                self.assertEqual(jd.lang, expected_lang)
                self.assertTrue(jd.is_structured)
                self.assertGreater(len(jd.raw_jd_text.strip()), 120)
                self.assertTrue(jd.must_have_skills)
                self.assertTrue(jd.boolean_queries)
                self.assertIsInstance(jd.knockout_rules, dict)

        en_cvs = get_competing_cvs("en")
        tr_cvs = get_competing_cvs("tr")
        self.assertEqual(len(en_cvs), 15)
        self.assertEqual(len(tr_cvs), 15)

        expected_tiers = {"strong", "mid", "weak", "keyword_stuffed", "broken_layout"}
        self.assertEqual({cv.tier for cv in en_cvs}, expected_tiers)
        self.assertEqual({cv.tier for cv in tr_cvs}, expected_tiers)

        # Ensure zero pool overlap and strict language separation
        self.assertFalse({cv.cv_id for cv in en_cvs} & {cv.cv_id for cv in tr_cvs})
        self.assertFalse({cv.text for cv in en_cvs} & {cv.text for cv in tr_cvs})

        tr_markers = (
            "deneyim",
            "eğitim",
            "yetenek",
            "üniversite",
            "geliştir",
            "mühendis",
            "bilgisayar",
            "yapay zeka",
            "özgeçmiş",
            "proje",
            "lisans",
            "staj",
            "uzman",
            "sistem",
        )
        for cv in tr_cvs:
            self.assertIsInstance(cv, CompetingCV)
            self.assertEqual(cv.lang, "tr")
            self.assertGreater(len(cv.text.strip()), 80)
            lowered = cv.text.lower()
            self.assertTrue(
                any(marker in lowered for marker in tr_markers),
                f"TR competing CV {cv.cv_id} lacks Turkish resume terms",
            )
            self.assertTrue(
                any(ch in cv.text for ch in "çğıİöşüÇĞÖŞÜ"),
                f"TR competing CV {cv.cv_id} lacks Turkish characters",
            )

        for cv in en_cvs:
            self.assertIsInstance(cv, CompetingCV)
            self.assertEqual(cv.lang, "en")
            self.assertGreater(len(cv.text.strip()), 80)
            lowered = cv.text.lower()
            self.assertTrue(
                any(w in lowered for w in ("experience", "education", "skills", "summary", "projects")),
                f"EN competing CV {cv.cv_id} lacks English resume structure",
            )
            self.assertFalse(
                any(ch in cv.text for ch in "ğıİöşüĞŞ"),
                f"EN competing CV {cv.cv_id} unexpectedly contains Turkish characters",
            )

        # Verify broken_layout CVs actually simulate column interleaving / layout artifacts
        for pool in (en_cvs, tr_cvs):
            broken = [cv for cv in pool if cv.tier == "broken_layout"]
            self.assertGreaterEqual(len(broken), 2)
            self.assertTrue(
                any("    " in cv.text or " | " in cv.text or "/" in cv.text for cv in broken),
                "broken_layout CVs must model column-interleaved or noisy text extraction",
            )

        # Verify caller mutation does not affect subsequent calls
        en_jds[0].must_have_skills.append("FAKE_SKILL")
        en_cvs.clear()
        self.assertNotIn("FAKE_SKILL", get_builtin_jds("en")[0].must_have_skills)
        self.assertEqual(len(get_competing_cvs("en")), 15)

        with self.assertRaises(ValueError):
            get_builtin_jds("fr")
        with self.assertRaises(ValueError):
            get_competing_cvs("de")

    def test_jds_include_real_market_gaps(self):
        from ats_sim.matching.corpus import get_builtin_jds

        all_jds = get_builtin_jds("en") + get_builtin_jds("tr")
        all_skills_text = "\n".join(
            " ".join(jd.must_have_skills + jd.nice_to_have_skills + jd.boolean_queries)
            + "\n"
            + jd.raw_jd_text
            for jd in all_jds
        ).lower()

        self.assertIn("kubernetes", all_skills_text)
        self.assertTrue("aws" in all_skills_text or "gcp" in all_skills_text)
        self.assertIn("aws", all_skills_text)
        self.assertIn("gcp", all_skills_text)
        self.assertIn("ci/cd", all_skills_text)
        self.assertIn("mlflow", all_skills_text)
        self.assertTrue("unit testing" in all_skills_text or "pytest" in all_skills_text)
        self.assertIn("pytest", all_skills_text)
        self.assertIn("docker", all_skills_text)
        self.assertIn("fastapi", all_skills_text)

        non_intern_jds = [jd for jd in all_jds if "intern" not in jd.title.lower()]
        self.assertEqual(len(non_intern_jds), len(all_jds))
        for jd in non_intern_jds:
            min_months = jd.knockout_rules.get("min_experience_months")
            self.assertIsInstance(min_months, int, msg=f"{jd.jd_id} missing int min_experience_months")
            self.assertGreaterEqual(min_months, 6, msg=f"{jd.jd_id} expected >= 6 months")
        self.assertTrue(
            any(jd.knockout_rules.get("min_experience_months", 0) >= 12 for jd in non_intern_jds),
            "Expected at least one non-intern JD requiring >= 12 months experience",
        )

        # Anti-cheating check: built-in JDs must not mention candidate-specific artifacts
        combined_raw = "\n".join(jd.raw_jd_text for jd in all_jds).lower()
        for candidate_leak in ("docneedle", "zettelkasten", "nazmi", "burdur", "el-cezeri", "arduino"):
            self.assertNotIn(candidate_leak, combined_raw)

    def test_load_custom_jd_txt_vs_json(self):
        from dataclasses import asdict
        import json

        from ats_sim.matching import JobPosting, get_builtin_jds, load_custom_jd

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            txt_path = tmp_path / "custom_posting.txt"
            txt_content = (
                "Senior Applied ML Engineer\n"
                "Requirements: 3+ years experience with Python, PyTorch, Kubernetes, AWS, "
                "CI/CD, MLflow, Docker, and pytest. Must speak English.\n"
            )
            txt_path.write_text(txt_content, encoding="utf-8")

            txt_jd = load_custom_jd(txt_path, default_lang="en")
            self.assertIsInstance(txt_jd, JobPosting)
            self.assertFalse(txt_jd.is_structured)
            self.assertEqual(txt_jd.lang, "en")
            self.assertEqual(txt_jd.raw_jd_text, txt_content.strip())
            self.assertEqual(txt_jd.must_have_skills, [])
            self.assertEqual(txt_jd.nice_to_have_skills, [])
            self.assertEqual(txt_jd.boolean_queries, [])
            self.assertEqual(txt_jd.knockout_rules, {})

            tr_txt_jd = load_custom_jd(txt_path, default_lang="tr")
            self.assertFalse(tr_txt_jd.is_structured)
            self.assertEqual(tr_txt_jd.lang, "tr")

            bom_txt_path = tmp_path / "bom_posting.txt"
            bom_txt_path.write_bytes(b"\xef\xbb\xbfML Platform Engineer\r\nKubernetes and AWS\r\n")
            bom_jd = load_custom_jd(bom_txt_path)
            self.assertEqual(bom_jd.title, "ML Platform Engineer")
            self.assertEqual(bom_jd.raw_jd_text, "ML Platform Engineer\nKubernetes and AWS")

            json_payload = {
                "jd_id": "custom_mlops_01",
                "title": "MLOps Platform Engineer",
                "lang": "en",
                "raw_jd_text": "Build scalable ML training and serving pipelines on AWS EKS.",
                "must_have_skills": ["Python", "Docker", "Kubernetes", "AWS"],
                "nice_to_have_skills": ["MLflow", "Terraform"],
                "boolean_queries": ["Python AND Kubernetes AND Docker AND AWS"],
                "knockout_rules": {
                    "min_experience_months": 12,
                    "requires_degree": True,
                    "required_languages": ["English"],
                    "location_requirement": "Remote",
                },
            }
            json_path = tmp_path / "custom_posting.json"
            json_path.write_text(json.dumps(json_payload), encoding="utf-8")

            json_jd = load_custom_jd(json_path)
            self.assertIsInstance(json_jd, JobPosting)
            self.assertTrue(json_jd.is_structured)
            self.assertEqual(json_jd.jd_id, "custom_mlops_01")
            self.assertEqual(json_jd.title, "MLOps Platform Engineer")
            self.assertEqual(json_jd.lang, "en")
            self.assertEqual(json_jd.raw_jd_text, json_payload["raw_jd_text"])
            self.assertEqual(json_jd.must_have_skills, json_payload["must_have_skills"])
            self.assertEqual(json_jd.nice_to_have_skills, json_payload["nice_to_have_skills"])
            self.assertEqual(json_jd.boolean_queries, json_payload["boolean_queries"])
            self.assertEqual(json_jd.knockout_rules, json_payload["knockout_rules"])

            # Verify asdict round-trip of built-in JD
            builtin_sample = get_builtin_jds("tr")[0]
            roundtrip_path = tmp_path / "roundtrip.json"
            roundtrip_path.write_text(
                json.dumps(asdict(builtin_sample), ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertEqual(load_custom_jd(roundtrip_path), builtin_sample)

            # Error handling checks
            with self.assertRaises(ValueError):
                load_custom_jd("")

            with self.assertRaises(FileNotFoundError):
                load_custom_jd(tmp_path / "missing.json")

            bad_ext = tmp_path / "posting.md"
            bad_ext.write_text("# Unsupported", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_custom_jd(bad_ext)

            empty_txt = tmp_path / "empty.txt"
            empty_txt.write_text("   \n\t ", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_custom_jd(empty_txt)

            bad_json = tmp_path / "malformed.json"
            bad_json.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_custom_jd(bad_json)

            incomplete_json = tmp_path / "incomplete.json"
            incomplete_json.write_text(json.dumps({"title": "Only Title"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_custom_jd(incomplete_json)

            false_struct_json = tmp_path / "false_struct.json"
            false_struct_json.write_text(
                json.dumps(
                    {
                        "title": "ML Engineer",
                        "raw_jd_text": "Valid raw text here.",
                        "must_have_skills": ["Python"],
                        "is_structured": False,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_custom_jd(false_struct_json)

            bad_types_json = tmp_path / "bad_types.json"
            bad_types_json.write_text(
                json.dumps(
                    {
                        "title": "ML Engineer",
                        "raw_jd_text": "Valid raw text here.",
                        "must_have_skills": "Python",
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_custom_jd(bad_types_json)

            bad_knockout_json = tmp_path / "bad_knockout.json"
            bad_knockout_json.write_text(
                json.dumps(
                    {
                        "title": "ML Engineer",
                        "raw_jd_text": "Valid raw text here.",
                        "must_have_skills": ["Python"],
                        "knockout_rules": {"min_experience_months": True},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_custom_jd(bad_knockout_json)


class TestLexicalBooleanAndIsolation(unittest.TestCase):
    """Verify BM25 pool ranking, recursive-descent Boolean AST, Turkish stemming, knockouts, and isolation."""

    def test_boolean_parser_exact_vs_stemmed(self):
        from ats_sim.matching.lexical_boolean import (
            evaluate_boolean_query,
            tokenize_text,
        )

        # Verify exact-mode tech token preservation vs stemmed-mode hyphen/slash splitting
        self.assertEqual(
            tokenize_text("YOLOv8-seg, C++, scikit-learn, 8-bit, CI/CD", "en", stemmed=False),
            ["yolov8-seg", "c++", "scikit-learn", "8-bit", "ci/cd"],
        )
        stemmed_tech = tokenize_text("YOLOv8-seg, C++, scikit-learn, 8-bit", "en", stemmed=True)
        self.assertIn("c++", stemmed_tech)
        self.assertIn("yolov8", stemmed_tech)
        self.assertIn("seg", stemmed_tech)
        self.assertIn("scikit", stemmed_tech)
        self.assertIn("learn", stemmed_tech)
        self.assertIn("8", stemmed_tech)
        self.assertIn("bit", stemmed_tech)

        query = '(PyTorch OR TensorFlow) AND "Natural Language Processing" AND Docker'
        text_nlp_abbr = "Built PyTorch and NLP (Transformers) inference services in Docker."
        text_nlp_full = "Built PyTorch and Natural Language Processing (NLP) services in Docker."

        passed_abbr_exact, missing_abbr_exact = evaluate_boolean_query(
            query, text_nlp_abbr, lang="en", mode="exact"
        )
        self.assertFalse(passed_abbr_exact)
        self.assertIn("Natural Language Processing", missing_abbr_exact)

        passed_full_exact, missing_full_exact = evaluate_boolean_query(
            query, text_nlp_full, lang="en", mode="exact"
        )
        self.assertTrue(passed_full_exact)
        self.assertEqual(missing_full_exact, [])

        passed_abbr_stemmed, missing_abbr_stemmed = evaluate_boolean_query(
            query, text_nlp_abbr, lang="en", mode="stemmed_taxonomy"
        )
        self.assertTrue(passed_abbr_stemmed)
        self.assertEqual(missing_abbr_stemmed, [])

        # Punctuated tech tokens: C++ must NOT match plain C; CI/CD & YOLOv8-seg behavior
        cpp_hit, _ = evaluate_boolean_query('"C++"', "Experience in C and Python", "en", "exact")
        self.assertFalse(cpp_hit)
        cpp_hit_stem, _ = evaluate_boolean_query('"C++"', "Experience in C and Python", "en", "stemmed_taxonomy")
        self.assertFalse(cpp_hit_stem)
        cpp_real, _ = evaluate_boolean_query('Python AND "C++"', "Experience in C++ and Python", "en", "exact")
        self.assertTrue(cpp_real)

        cicd_exact, _ = evaluate_boolean_query('"CI/CD"', "Automated CI/CD pipelines", "en", "exact")
        self.assertTrue(cicd_exact)
        cicd_sep, _ = evaluate_boolean_query('"CI/CD"', "Automated CI and CD pipelines", "en", "exact")
        self.assertFalse(cicd_sep)
        cicd_tax, _ = evaluate_boolean_query('"CI/CD"', "GitHub Actions workflows", "en", "stemmed_taxonomy")
        self.assertTrue(cicd_tax)

        yolo_exact, _ = evaluate_boolean_query("YOLOv8", "Trained YOLOv8-seg detector", "en", "exact")
        self.assertFalse(yolo_exact)
        yolo_stem, _ = evaluate_boolean_query("YOLOv8", "Trained YOLOv8-seg detector", "en", "stemmed_taxonomy")
        self.assertTrue(yolo_stem)

        # Column-merge adjacency check & NOT operator precedence
        onnx_split, _ = evaluate_boolean_query('"ONNX Runtime"', "ONNX NLP Runtime", "en", "exact")
        self.assertFalse(onnx_split)
        onnx_adj, _ = evaluate_boolean_query('"ONNX Runtime"', "Exported via ONNX Runtime", "en", "exact")
        self.assertTrue(onnx_adj)

        not_pass, _ = evaluate_boolean_query("Python AND NOT (Java OR PHP)", "Python PyTorch", "en", "exact")
        self.assertTrue(not_pass)
        not_fail, not_missing = evaluate_boolean_query("Python AND NOT (Java OR PHP)", "Python PHP", "en", "exact")
        self.assertFalse(not_fail)
        self.assertTrue(any("NOT" in item for item in not_missing))

    def test_turkish_stemming_and_case_folding(self):
        from ats_sim.matching.lexical_boolean import (
            evaluate_boolean_query,
            tokenize_text,
        )

        stems = tokenize_text("İSTANBUL EĞİTİMİ", "tr", stemmed=True)
        self.assertEqual(stems, ["istanbul", "eğit"])
        for tok in stems:
            self.assertNotIn("i\u0307", tok)
            self.assertNotIn("\u0307", tok)

        bilingual_stems = tokenize_text("BİLGİSAYARLI GÖRÜ VE DOĞAL DİL İŞLEME", "tr", stemmed=True)
        self.assertTrue(bilingual_stems)
        for tok in bilingual_stems:
            self.assertNotIn("i\u0307", tok)

        # Cross-lingual TR/EN taxonomy resolution in stemmed_taxonomy mode
        ok_tr_cv, _ = evaluate_boolean_query(
            '"Computer Vision" AND "Large Language Model" AND "CI/CD"',
            "Bilgisayarlı Görü, Büyük Dil Modeli ve CI/CD deneyimi",
            lang="tr",
            mode="stemmed_taxonomy",
        )
        self.assertTrue(ok_tr_cv)

    def test_downstream_isolation_no_cheating(self):
        import inspect

        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching import corpus, lexical_boolean

        # Anti-cheating invariant: matcher module must never import ground_truth
        src = inspect.getsource(lexical_boolean)
        self.assertNotIn("ground_truth", src)
        self.assertNotIn("GroundTruthCV", src)

        base_fields = {
            "experience_months": 14,
            "experiences": [{"title": "ML Engineer", "company": "Acme", "months": 14}],
            "education": [{"degree": "B.S. in Computer Science", "institution": "Test Uni"}],
            "languages": [{"language": "English", "level": "Fluent"}],
            "location": "Remote",
        }
        parsed_with_docker = ParsedProfileResult(
            profile_id="textkernel_lever_class",
            label="Test Profile",
            lang="en",
            engine_used="tika_xml",
            recovered_text=(
                "Jane Doe\nMachine Learning Engineer\nSUMMARY\n"
                "Built Python, PyTorch, SQL, Git, and Docker inference pipelines."
            ),
            fields=base_fields,
        )
        parsed_without_docker = ParsedProfileResult(
            profile_id="textkernel_lever_class",
            label="Test Profile",
            lang="en",
            engine_used="tika_xml",
            recovered_text=(
                "Jane Doe\nMachine Learning Engineer\nSUMMARY\n"
                "Built Python, PyTorch, SQL, Git inference pipelines."
            ),
            fields=base_fields,
        )

        jd = corpus.JobPosting(
            jd_id="test_isolation_jd",
            title="ML Engineer",
            lang="en",
            is_structured=True,
            raw_jd_text=(
                "ML Engineer\nRequirements: Python, PyTorch, Docker, SQL, Git, Kubernetes, AWS."
            ),
            must_have_skills=["Python", "Docker", "PyTorch"],
            nice_to_have_skills=["Kubernetes"],
            boolean_queries=["Python AND Docker"],
            knockout_rules={"min_experience_months": 12, "requires_degree": True},
        )
        pool = corpus.get_competing_cvs("en")

        res_with = lexical_boolean.run_lexical_and_boolean_match(parsed_with_docker, jd, pool)
        res_without = lexical_boolean.run_lexical_and_boolean_match(parsed_without_docker, jd, pool)

        q_with = res_with["boolean_results"]["per_query"][0]
        q_without = res_without["boolean_results"]["per_query"][0]
        self.assertTrue(q_with["exact_passed"])
        self.assertTrue(q_with["stemmed_taxonomy_passed"])
        self.assertFalse(q_without["exact_passed"])
        self.assertFalse(q_without["stemmed_taxonomy_passed"])
        self.assertIn("Docker", q_without["exact_missing"])

        for bm25_mode in ("exact", "stemmed"):
            self.assertLess(
                res_without["bm25"][bm25_mode]["candidate_score"],
                res_with["bm25"][bm25_mode]["candidate_score"],
            )

    def test_unstructured_txt_jd_marks_structured_fields_na(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting, get_competing_cvs
        from ats_sim.matching.lexical_boolean import run_lexical_and_boolean_match

        parsed = ParsedProfileResult(
            profile_id="greenhouse_ashby_class",
            label="Greenhouse Class",
            lang="en",
            engine_used="pymupdf_blocks",
            recovered_text=(
                "ML Engineer with Python, PyTorch, NLP (Transformers), and Docker experience."
            ),
            fields={"experience_months": 4},
        )
        txt_jd = JobPosting(
            jd_id="custom_unstructured",
            title="Applied ML Engineer",
            lang="en",
            is_structured=False,
            raw_jd_text=(
                "Applied ML Engineer\n"
                "We need Python, PyTorch, Natural Language Processing, Docker, and Kubernetes."
            ),
        )
        res = run_lexical_and_boolean_match(parsed, txt_jd, get_competing_cvs("en"))

        self.assertEqual(res["boolean_results"], "N/A")
        self.assertEqual(res["knockout_results"], "N/A")

        for mode in ("exact", "stemmed"):
            bm = res["bm25"][mode]
            self.assertEqual(bm["mode"], mode)
            self.assertEqual(bm["total_pool"], 16)
            self.assertGreaterEqual(bm["rank"], 1)
            self.assertLessEqual(bm["rank"], 16)
            self.assertGreaterEqual(bm["percentile"], 0.0)
            self.assertLessEqual(bm["percentile"], 100.0)
            self.assertIsInstance(bm["candidate_score"], float)
            self.assertIsInstance(bm["top_competitor_score"], float)

        tax = res["taxonomy_hits"]
        self.assertIsInstance(tax, dict)
        self.assertIn("python", tax["jd_concepts"])
        self.assertIn("pytorch", tax["jd_concepts"])
        self.assertIn("natural language processing", tax["jd_concepts"])
        self.assertIn("kubernetes", tax["jd_concepts"])
        self.assertIn("natural language processing", tax["matched_concepts"])
        self.assertIn("kubernetes", tax["missing_concepts"])

    def test_knockout_rules_and_language_pool_separation(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting, get_competing_cvs
        from ats_sim.matching.lexical_boolean import run_lexical_and_boolean_match

        tr_jd = JobPosting(
            jd_id="tr_ko_check",
            title="Junior AI Mühendisi",
            lang="tr",
            is_structured=True,
            raw_jd_text="Python, PyTorch, Docker bilen mühendis.",
            must_have_skills=["Python", "PyTorch"],
            boolean_queries=["Python AND PyTorch"],
            knockout_rules={
                "min_experience_months": 12,
                "requires_degree": True,
                "required_languages": ["Turkish", "English"],
                "location_requirement": "Hibrit / Uzaktan (İstanbul)",
            },
        )
        parsed_tr = ParsedProfileResult(
            profile_id="tr_kariyer_hrpeak_class",
            label="TR Class",
            lang="tr",
            engine_used="pdftotext_default",
            recovered_text="Python, PyTorch, Bilgisayarlı Görü.",
            fields={
                "experience_months": 4,
                "experiences": [{"title": "Makine Öğrenimi Stajyeri", "company": "Test", "months": 4}],
                "education": [{"degree": "Bilişim Sistemleri ve Teknolojileri - Lisans", "institution": "MAKÜ"}],
                "languages": [
                    {"language": "Türkçe", "level": "Anadil"},
                    {"language": "İngilizce", "level": "İleri-Orta Seviye"},
                ],
                "location": "Türkiye (Taşınmaya Açık / Uzaktan Çalışabilir)",
            },
        )

        res = run_lexical_and_boolean_match(parsed_tr, tr_jd, get_competing_cvs("tr"))
        ko = res["knockout_results"]
        self.assertEqual(ko["overall_status"], "FAIL")
        self.assertEqual(ko["checks"]["min_experience_months"]["status"], "FAIL")
        self.assertIn("4", ko["checks"]["min_experience_months"]["reason"])
        self.assertEqual(ko["checks"]["requires_degree"]["status"], "PASS")
        self.assertEqual(ko["checks"]["required_languages"]["status"], "PASS")
        self.assertEqual(ko["checks"]["location_requirement"]["status"], "PASS")

        # Dropped fields must yield UNKNOWN rather than guessing from text
        parsed_dropped = ParsedProfileResult(
            profile_id="workday_taleo_class",
            label="Workday Class",
            lang="tr",
            engine_used="pdftotext_layout",
            recovered_text="Python PyTorch English Turkish",
            fields={
                "experience_months": 0,
                "experiences": [],
                "education": [],
                "languages": [],
                "location": None,
                "unmapped_headings": ["MESLEKİ DENEYİM", "EĞİTİM BİLGİLERİ"],
            },
        )
        res_drop = run_lexical_and_boolean_match(parsed_dropped, tr_jd, get_competing_cvs("tr"))
        ko_drop = res_drop["knockout_results"]
        self.assertEqual(ko_drop["overall_status"], "UNKNOWN")
        self.assertEqual(ko_drop["checks"]["min_experience_months"]["status"], "UNKNOWN")
        self.assertEqual(ko_drop["checks"]["requires_degree"]["status"], "UNKNOWN")
        self.assertEqual(ko_drop["checks"]["required_languages"]["status"], "UNKNOWN")
        self.assertEqual(ko_drop["checks"]["location_requirement"]["status"], "UNKNOWN")

        # Mismatched competing CV language pool must raise ValueError
        with self.assertRaises(ValueError):
            run_lexical_and_boolean_match(parsed_tr, tr_jd, get_competing_cvs("en"))

    def test_corpus_queries_malformed_queries_and_empty_text_guards(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import get_builtin_jds, get_competing_cvs
        from ats_sim.matching.lexical_boolean import (
            evaluate_boolean_query,
            run_lexical_and_boolean_match,
        )

        # Every built-in EN & TR Boolean query must parse and evaluate cleanly
        for lang in ("en", "tr"):
            sample_text = get_competing_cvs(lang)[0].text
            for jd in get_builtin_jds(lang):
                for query in jd.boolean_queries:
                    ok_ex, _ = evaluate_boolean_query(query, sample_text, lang=lang, mode="exact")
                    ok_st, _ = evaluate_boolean_query(
                        query, sample_text, lang=lang, mode="stemmed_taxonomy"
                    )
                    self.assertIsInstance(ok_ex, bool)
                    self.assertIsInstance(ok_st, bool)

        # Malformed Boolean queries must fail loudly with ValueError
        for bad_query in ("", "(Python AND", "Python OR )", '"unclosed phrase', "Python Docker"):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_query!r}"):
                evaluate_boolean_query(bad_query, "Python Docker", lang="en", mode="exact")

        # Prevent false positives across distinct tools (Prometheus != Grafana, Hugging Face != Transformers)
        prom_hits_graf, _ = evaluate_boolean_query(
            "Grafana", "Prometheus observability", lang="en", mode="stemmed_taxonomy"
        )
        self.assertFalse(prom_hits_graf)

        # Empty recovered_text must never crash BM25 or taxonomy matching
        empty_parsed = ParsedProfileResult(
            profile_id="workday_taleo_class",
            label="Empty Parse",
            lang="en",
            engine_used="NONE",
            recovered_text="",
            fields={},
        )
        jd_en = get_builtin_jds("en")[0]
        res_empty = run_lexical_and_boolean_match(empty_parsed, jd_en, get_competing_cvs("en"))
        self.assertEqual(res_empty["bm25"]["exact"]["candidate_score"], 0.0)
        self.assertEqual(res_empty["bm25"]["stemmed"]["candidate_score"], 0.0)
        self.assertEqual(res_empty["taxonomy_hits"]["matched_concepts"], [])

    def test_review_round1_location_tr_ascii_i_degree_and_wb_fixes(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting, get_competing_cvs
        from ats_sim.matching.lexical_boolean import (
            evaluate_boolean_query,
            extract_taxonomy_hits,
            run_lexical_and_boolean_match,
        )

        # 1. Location knockout: ASCII Istanbul/Izmir, EN/TR Turkey/Türkiye, and non-hardcoded cities
        def _eval_loc(req: str, cand_loc: str) -> str:
            jd = JobPosting(
                jd_id="loc_test",
                title="ML Engineer",
                lang="en",
                is_structured=True,
                raw_jd_text="Python PyTorch",
                knockout_rules={"location_requirement": req},
            )
            parsed = ParsedProfileResult(
                profile_id="test",
                label="Test",
                lang="en",
                engine_used="test",
                recovered_text="Python PyTorch",
                fields={"location": cand_loc},
            )
            return run_lexical_and_boolean_match(parsed, jd, [])["knockout_results"]["checks"][
                "location_requirement"
            ]["status"]

        self.assertEqual(_eval_loc("Hybrid (Istanbul)", "Istanbul, Turkey"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Istanbul)", "İstanbul, Türkiye"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Izmir)", "İzmir, Türkiye"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Amsterdam)", "Amsterdam, Netherlands"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Burdur)", "Burdur, Türkiye"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Turkey)", "Burdur, Türkiye"), "PASS")
        self.assertEqual(_eval_loc("Hybrid (Ankara, Turkey)", "İstanbul, Türkiye"), "FAIL")

        # 2. Turkish uppercase-I tech terms in stemmed Boolean mode and Turkish stemmed BM25
        for query, text in (
            ("FastAPI", "fastapi deneyimi"),
            ("API", "rest api geliştirme"),
            ('"REST API"', "rest api geliştirme"),
            ("OpenAI", "openai modelleri ile çalıştı"),
            ("NVIDIA", "nvidia jetson deneyimi"),
        ):
            ok_stem, missing_stem = evaluate_boolean_query(query, text, lang="tr", mode="stemmed")
            self.assertTrue(ok_stem, msg=f"Expected {query!r} to match {text!r} in tr stemmed: {missing_stem}")
            ok_tax, missing_tax = evaluate_boolean_query(
                query, text, lang="tr", mode="stemmed_taxonomy"
            )
            self.assertTrue(ok_tax, msg=f"Expected {query!r} to match {text!r} in tr stemmed_taxonomy: {missing_tax}")

        jd_tr_tech = JobPosting(
            jd_id="tr_ascii_i_bm25",
            title="AI Engineer",
            lang="tr",
            is_structured=False,
            raw_jd_text="FastAPI OpenAI NVIDIA API geliştirici aranıyor.",
        )
        pool_tr = get_competing_cvs("tr")
        parsed_tr_lower = ParsedProfileResult(
            profile_id="tr_lower",
            label="TR Lower",
            lang="tr",
            engine_used="test",
            recovered_text="fastapi openai nvidia api deneyimi bulunan mühendis.",
            fields={},
        )
        parsed_tr_missing = ParsedProfileResult(
            profile_id="tr_none",
            label="TR Missing",
            lang="tr",
            engine_used="test",
            recovered_text="deneyimi bulunan mühendis.",
            fields={},
        )
        parsed_tr_upper = ParsedProfileResult(
            profile_id="tr_upper",
            label="TR Upper",
            lang="tr",
            engine_used="test",
            recovered_text="FastAPI OpenAI NVIDIA API deneyimi bulunan mühendis.",
            fields={},
        )
        bm25_upper = run_lexical_and_boolean_match(parsed_tr_upper, jd_tr_tech, pool_tr)["bm25"]["stemmed"]
        bm25_lower = run_lexical_and_boolean_match(parsed_tr_lower, jd_tr_tech, pool_tr)["bm25"]["stemmed"]
        bm25_none = run_lexical_and_boolean_match(parsed_tr_missing, jd_tr_tech, pool_tr)["bm25"]["stemmed"]
        self.assertGreater(bm25_lower["candidate_score"], bm25_none["candidate_score"])
        self.assertAlmostEqual(bm25_upper["candidate_score"], bm25_lower["candidate_score"], places=4)

        # 3. Degree knockout must reject bootcamps/certificates/high-school diplomas
        def _eval_deg(deg_text: str) -> str:
            jd = JobPosting(
                jd_id="deg_test",
                title="ML Engineer",
                lang="en",
                is_structured=True,
                raw_jd_text="Python",
                knockout_rules={"requires_degree": True},
            )
            parsed = ParsedProfileResult(
                profile_id="test",
                label="Test",
                lang="en",
                engine_used="test",
                recovered_text="Python",
                fields={"education": [{"degree": deg_text, "institution": "Test Org"}]},
            )
            return run_lexical_and_boolean_match(parsed, jd, [])["knockout_results"]["checks"][
                "requires_degree"
            ]["status"]

        self.assertEqual(_eval_deg("Data Science Bootcamp Certificate"), "FAIL")
        self.assertEqual(_eval_deg("Software Engineering Bootcamp"), "FAIL")
        self.assertEqual(_eval_deg("High School Diploma"), "FAIL")
        self.assertEqual(_eval_deg("MS Office Specialist"), "FAIL")
        self.assertEqual(_eval_deg("B.S. in Computer Science"), "PASS")
        self.assertEqual(_eval_deg("Bilişim Sistemleri ve Teknolojileri - Lisans"), "PASS")
        self.assertEqual(_eval_deg("Önlisans, Bilgisayar Programcılığı"), "PASS")

        # 4. W&B / Weights & Biases must NOT collide with "W. B." or "weights, biases"
        hits_wb_false = extract_taxonomy_hits(
            "Experiment tracking with W&B",
            "Co-authored by W. B. Smith on neural network weights, biases, and gradients.",
            lang="en",
        )
        self.assertIn("weights & biases", hits_wb_false["jd_concepts"])
        self.assertNotIn("weights & biases", hits_wb_false["matched_concepts"])

        hits_wb_true = extract_taxonomy_hits(
            "Experiment tracking with W&B",
            "Tracked training ablations using W&B and MLflow.",
            lang="en",
        )
        self.assertIn("weights & biases", hits_wb_true["matched_concepts"])

        hits_weights_true = extract_taxonomy_hits(
            "Experiment tracking with Weights & Biases",
            "Logged metrics to Weights & Biases.",
            lang="en",
        )
        self.assertIn("weights & biases", hits_weights_true["matched_concepts"])

        wb_bool_false, _ = evaluate_boolean_query(
            '"Weights & Biases"',
            "Neural network weights, biases, and activations.",
            lang="en",
            mode="exact",
        )
        self.assertFalse(wb_bool_false)
        wb_bool_true, _ = evaluate_boolean_query(
            '"Weights & Biases"',
            "Tracked runs in Weights & Biases.",
            lang="en",
            mode="exact",
        )
        self.assertTrue(wb_bool_true)

    def test_wb_ampersand_guard_in_stemmed_taxonomy_mode(self):
        from ats_sim.matching.lexical_boolean import evaluate_boolean_query

        for lang in ("en", "tr"):
            false_hit, missing = evaluate_boolean_query(
                '"Weights & Biases"',
                "Neural network weights, biases, and gradient updates.",
                lang=lang,
                mode="stemmed_taxonomy",
            )
            self.assertFalse(
                false_hit,
                msg=f"Weights & Biases must not match 'weights, biases' in {lang} stemmed_taxonomy",
            )
            self.assertIn("Weights & Biases", missing)

            for valid_text in (
                "Tracked ablations using W&B and PyTorch.",
                "Logged training metrics via wandb.",
                "Experiment tracking with Weights & Biases.",
                "Experiment tracking with Weights and Biases.",
            ):
                ok_hit, missing_ok = evaluate_boolean_query(
                    '"Weights & Biases"',
                    valid_text,
                    lang=lang,
                    mode="stemmed_taxonomy",
                )
                self.assertTrue(
                    ok_hit,
                    msg=f"Expected 'Weights & Biases' to match {valid_text!r} in {lang} stemmed_taxonomy (missing={missing_ok})",
                )


def _qwen3_reranker_weights_available() -> bool:
    import importlib.util

    if importlib.util.find_spec("torch") is None or importlib.util.find_spec("transformers") is None:
        return False
    if importlib.util.find_spec("huggingface_hub") is None:
        return False
    try:
        from huggingface_hub import try_to_load_from_cache

        cached = try_to_load_from_cache(ats_sim.DEFAULT_RERANKER_MODEL, "model.safetensors")
        return isinstance(cached, str) and Path(cached).is_file()
    except Exception:
        return False


class TestCriteriaAndSemanticMatcher(unittest.TestCase):
    """Verify TF-IDF similarity, verbatim criteria matrix, isolation, and Qwen3-Reranker inference."""

    def test_no_semantic_flag_reports_skipped_honestly(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import get_builtin_jds
        from ats_sim.matching.criteria_semantic import run_criteria_and_semantic_match

        jd_en = get_builtin_jds("en")[0]
        parsed = ParsedProfileResult(
            profile_id="greenhouse_ashby_class",
            label="Greenhouse Class",
            lang="en",
            engine_used="pymupdf_blocks",
            recovered_text=(
                "EXPERIENCE\n"
                "Machine Learning Intern at Deep Think Technology\n"
                "Built PyTorch and FastAPI inference microservices containerized with Docker and Git.\n"
                "Maintained PostgreSQL feature tables and REST API validation tests with pytest.\n"
            ),
            fields={},
        )

        res = run_criteria_and_semantic_match(parsed, jd_en, use_semantic=False)
        self.assertEqual(res["semantic_status"], "SKIPPED")
        self.assertIsNone(res["semantic_prob"])
        self.assertIsNone(res["semantic_logit"])
        self.assertIsNone(res["semantic_model"])
        self.assertTrue(res["reason"])
        self.assertIsInstance(res["tfidf_cosine"], float)
        self.assertGreaterEqual(res["tfidf_cosine"], 0.0)
        self.assertLessEqual(res["tfidf_cosine"], 1.0)
        self.assertIsInstance(res["criteria_matrix"], list)
        self.assertTrue(all(row["rerank_prob"] is None for row in res["criteria_matrix"]))

        # Missing weights/deps when use_semantic=True must also degrade cleanly to SKIPPED
        with patch(
            "ats_sim.matching.criteria_semantic.is_reranker_available",
            return_value=(False, "Weights unavailable in test"),
        ):
            res_missing = run_criteria_and_semantic_match(parsed, jd_en, use_semantic=True)
        self.assertEqual(res_missing["semantic_status"], "SKIPPED")
        self.assertIsNone(res_missing["semantic_prob"])
        self.assertIn("unavailable", res_missing["reason"].lower())

    def test_criteria_matrix_verbatim_span_and_isolation(self):
        import inspect

        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching import criteria_semantic
        from ats_sim.matching.corpus import JobPosting
        from ats_sim.matching.criteria_semantic import run_criteria_and_semantic_match

        # Anti-cheating static check: criteria_semantic must never import ground_truth
        src = inspect.getsource(criteria_semantic)
        self.assertNotIn("GroundTruthCV", src)
        self.assertNotIn("ground_truth", src)

        jd = JobPosting(
            jd_id="crit_test",
            title="ML Serving Engineer",
            lang="en",
            is_structured=True,
            raw_jd_text=(
                "Looking for an ML Serving Engineer experienced with PyTorch, ONNX Runtime, "
                "SQL databases, and Kubernetes cluster orchestration."
            ),
            must_have_skills=["PyTorch", "ONNX Runtime", "Kubernetes", "SQL"],
            nice_to_have_skills=["Docker"],
        )

        # recovered_text includes PyTorch, wrapped ONNX\nRuntime, and SQLite (partial for SQL),
        # while strictly omitting Kubernetes and Docker even though fields claims Docker.
        recovered = (
            "SUMMARY\n"
            "Applied ML engineer focused on inference optimization.\n"
            "EXPERIENCE\n"
            "Developed PyTorch vision pipelines and exported quantized models via ONNX\n"
            "Runtime (ORT Mobile) backed by SQLite telemetry storage.\n"
        )
        parsed = ParsedProfileResult(
            profile_id="workday_taleo_class",
            label="Workday Class",
            lang="en",
            engine_used="pdftotext_layout",
            recovered_text=recovered,
            fields={"skill_tokens": ["Docker", "Kubernetes"]},
        )

        res = run_criteria_and_semantic_match(parsed, jd, use_semantic=False)
        by_req = {row["requirement"]: row for row in res["criteria_matrix"]}

        self.assertEqual(by_req["PyTorch"]["tier"], "must_have")
        self.assertEqual(by_req["PyTorch"]["status"], "Meets")
        self.assertIsNotNone(by_req["PyTorch"]["evidence_span"])
        self.assertIn(by_req["PyTorch"]["evidence_span"], recovered)

        self.assertEqual(by_req["ONNX Runtime"]["status"], "Meets")
        self.assertIsNotNone(by_req["ONNX Runtime"]["evidence_span"])
        self.assertIn(by_req["ONNX Runtime"]["evidence_span"], recovered)

        self.assertEqual(by_req["SQL"]["status"], "Partial")
        self.assertIsNotNone(by_req["SQL"]["evidence_span"])
        self.assertIn(by_req["SQL"]["evidence_span"], recovered)

        # Kubernetes and Docker are absent from recovered_text; must be Missing (never peek at fields/GT)
        self.assertEqual(by_req["Kubernetes"]["status"], "Missing")
        self.assertIsNone(by_req["Kubernetes"]["evidence_span"])
        self.assertEqual(by_req["Docker"]["tier"], "nice_to_have")
        self.assertEqual(by_req["Docker"]["status"], "Missing")
        self.assertIsNone(by_req["Docker"]["evidence_span"])

        # Every non-None evidence_span must be an exact verbatim substring of recovered_text
        for row in res["criteria_matrix"]:
            if row["evidence_span"] is not None:
                self.assertIn(row["evidence_span"], recovered)

        # Wrapper library "llama-cpp-python" must NOT falsely satisfy "C++"
        jd_cpp = JobPosting(
            jd_id="cpp_guard",
            title="C++ Edge Engineer",
            lang="en",
            is_structured=True,
            raw_jd_text="Require C++ and OpenCV.",
            must_have_skills=["C++", "OpenCV"],
        )
        parsed_no_cpp = ParsedProfileResult(
            profile_id="textkernel_lever_class",
            label="Textkernel Class",
            lang="en",
            engine_used="tika_xml",
            recovered_text="Built local LLM desktop tool in Python using llama-cpp-python and OpenCV.",
            fields={},
        )
        res_cpp = run_criteria_and_semantic_match(parsed_no_cpp, jd_cpp, use_semantic=False)
        by_cpp = {row["requirement"]: row for row in res_cpp["criteria_matrix"]}
        self.assertEqual(by_cpp["C++"]["status"], "Missing")
        self.assertIsNone(by_cpp["C++"]["evidence_span"])
        self.assertEqual(by_cpp["OpenCV"]["status"], "Meets")

        # Turkish uppercase İ/I handling in criteria_matrix (e.g. DOĞAL DİL İŞLEME)
        jd_tr_crit = JobPosting(
            jd_id="tr_crit",
            title="NLP Geliştirici",
            lang="tr",
            is_structured=True,
            raw_jd_text="Doğal Dil İşleme ve Bilgisayarlı Görü tecrübesi.",
            must_have_skills=["Doğal Dil İşleme", "Kubernetes"],
        )
        parsed_tr_upper = ParsedProfileResult(
            profile_id="tr_kariyer_hrpeak_class",
            label="TR Class",
            lang="tr",
            engine_used="pdftotext_default",
            recovered_text="TEKNİK PROFİL\nDOĞAL DİL İŞLEME VE DERİN ÖĞRENME PROJELERİ GELİŞTİRDİM.",
            fields={},
        )
        res_tr_crit = run_criteria_and_semantic_match(parsed_tr_upper, jd_tr_crit, use_semantic=False)
        by_tr = {row["requirement"]: row for row in res_tr_crit["criteria_matrix"]}
        self.assertEqual(by_tr["Doğal Dil İşleme"]["status"], "Meets")
        self.assertIn(by_tr["Doğal Dil İşleme"]["evidence_span"], parsed_tr_upper.recovered_text)
        self.assertEqual(by_tr["Kubernetes"]["status"], "Missing")

    def test_review_round1_turkish_ascii_i_criteria_dict_lookup(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting
        from ats_sim.matching.criteria_semantic import run_criteria_and_semantic_match

        jd_tr = JobPosting(
            jd_id="tr_ascii_i_lookup",
            title="Yapay Zeka Servisleme Mühendisi",
            lang="tr",
            is_structured=True,
            raw_jd_text="REST API, ONNX RUNTIME ve dağıtık çıkarım deneyimi.",
            must_have_skills=["REST API", "ONNX RUNTIME", "DISTRIBUTED INFERENCE"],
        )

        parsed_partial = ParsedProfileResult(
            profile_id="tr_kariyer_hrpeak_class",
            label="TR Class",
            lang="tr",
            engine_used="pdftotext_default",
            recovered_text=(
                "MESLEKİ DENEYİM\n"
                "FastAPI ile yüksek hacimli çıkarım uç noktaları geliştirdim.\n"
                "Eğitilen modelleri ONNX formatına aktardım ve distributed inference denemeleri yaptım."
            ),
            fields={},
        )
        res_partial = run_criteria_and_semantic_match(parsed_partial, jd_tr, use_semantic=False)
        by_partial = {row["requirement"]: row for row in res_partial["criteria_matrix"]}

        # REST API -> FastAPI partial relationship must not fail due to TR "I -> ı" folding ("rest apı")
        self.assertEqual(by_partial["REST API"]["status"], "Partial")
        self.assertIsNotNone(by_partial["REST API"]["evidence_span"])
        self.assertIn(by_partial["REST API"]["evidence_span"], parsed_partial.recovered_text)

        # Uppercase "ONNX RUNTIME" must respect _NARROW_DIRECT_ALIASES: bare "ONNX" is Partial, not Meets
        self.assertEqual(by_partial["ONNX RUNTIME"]["status"], "Partial")
        self.assertIsNotNone(by_partial["ONNX RUNTIME"]["evidence_span"])
        self.assertIn(by_partial["ONNX RUNTIME"]["evidence_span"], parsed_partial.recovered_text)

        # Multi-word ASCII uppercase requirement in TR JD must still match lowercase English phrase
        self.assertEqual(by_partial["DISTRIBUTED INFERENCE"]["status"], "Meets")
        self.assertIn(
            by_partial["DISTRIBUTED INFERENCE"]["evidence_span"],
            parsed_partial.recovered_text,
        )

        # Full "ONNX Runtime" in TR CV must award Meets for uppercase "ONNX RUNTIME"
        parsed_meets = ParsedProfileResult(
            profile_id="tr_kariyer_hrpeak_class",
            label="TR Class",
            lang="tr",
            engine_used="pdftotext_default",
            recovered_text="ONNX Runtime (ORT Mobile) ve FastAPI ile üretim servisi geliştirdim.",
            fields={},
        )
        res_meets = run_criteria_and_semantic_match(parsed_meets, jd_tr, use_semantic=False)
        by_meets = {row["requirement"]: row for row in res_meets["criteria_matrix"]}
        self.assertEqual(by_meets["ONNX RUNTIME"]["status"], "Meets")
        self.assertIn(by_meets["ONNX RUNTIME"]["evidence_span"], parsed_meets.recovered_text)

    def test_empty_short_punctuation_and_unstructured_jd_boundaries(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting, get_builtin_jds
        from ats_sim.matching.criteria_semantic import run_criteria_and_semantic_match

        jd_en = get_builtin_jds("en")[0]

        for bad_text in ("", "   \n  ", "...", "PyTorch engineer"):
            parsed_bad = ParsedProfileResult(
                profile_id="workday_taleo_class",
                label="Bad Parse",
                lang="en",
                engine_used="NONE",
                recovered_text=bad_text,
                fields={},
            )
            res = run_criteria_and_semantic_match(parsed_bad, jd_en, use_semantic=False)
            self.assertEqual(res["match_band"], "Needs Manual Review")
            self.assertIsInstance(res["tfidf_cosine"], float)
            if bad_text in ("", "   \n  ", "..."):
                self.assertEqual(res["tfidf_cosine"], 0.0)

        # Unstructured .txt JD must report criteria_matrix == "N/A" while computing TF-IDF & band
        txt_jd = JobPosting(
            jd_id="custom_unstructured",
            title="AI Engineer",
            lang="tr",
            is_structured=False,
            raw_jd_text="İstanbul ekibimiz için PyTorch, Doğal Dil İşleme (NLP) ve RAG deneyimli mühendis aranıyor.",
        )
        parsed_tr = ParsedProfileResult(
            profile_id="tr_kariyer_hrpeak_class",
            label="TR Class",
            lang="tr",
            engine_used="pdftotext_default",
            recovered_text=(
                "TEKNİK PROFİL\n"
                "İstanbul merkezli projelerde PyTorch, Doğal Dil İşleme (NLP), Transformers ve RAG mimarileriyle "
                "yerel çıkarım ve belge işleme sistemleri geliştirdim."
            ),
            fields={},
        )
        res_txt = run_criteria_and_semantic_match(parsed_tr, txt_jd, use_semantic=False)
        self.assertEqual(res_txt["criteria_matrix"], "N/A")
        self.assertGreater(res_txt["tfidf_cosine"], 0.1)
        self.assertIn(
            res_txt["match_band"],
            {"Strong Match", "Good Match", "Partial Match", "Limited Match"},
        )

    def test_empty_must_have_skills_structured_jds_ratio_and_match_band(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting
        from ats_sim.matching.criteria_semantic import run_criteria_and_semantic_match

        long_cv_text = (
            "SUMMARY\n"
            "Machine Learning Engineer building PyTorch, FastAPI, and NLP Transformers pipelines "
            "with reproducible Docker containers and REST API inference endpoints."
        )
        parsed_long = ParsedProfileResult(
            profile_id="greenhouse_ashby_class",
            label="Greenhouse Class",
            lang="en",
            engine_used="pymupdf_blocks",
            recovered_text=long_cv_text,
            fields={},
        )

        # (must=[], nice=[...]) must NOT inflate must_have_ratio to 1.0
        jd_nice_only = JobPosting(
            jd_id="nice_only_jd",
            title="Platform ML Engineer",
            lang="en",
            is_structured=True,
            raw_jd_text="Seeking engineer experienced with Kubernetes, Terraform, and AWS EKS.",
            must_have_skills=[],
            nice_to_have_skills=["Kubernetes", "Terraform", "AWS"],
        )
        res_nice_miss = run_criteria_and_semantic_match(parsed_long, jd_nice_only, use_semantic=False)
        self.assertIsNone(res_nice_miss["criteria_summary"]["must_have_ratio"])
        self.assertEqual(res_nice_miss["criteria_summary"]["overall_ratio"], 0.0)
        self.assertEqual(res_nice_miss["match_band"], "Limited Match")

        parsed_partial_nice = ParsedProfileResult(
            profile_id="greenhouse_ashby_class",
            label="Greenhouse Class",
            lang="en",
            engine_used="pymupdf_blocks",
            recovered_text=(
                "EXPERIENCE\n"
                "Deployed containerized ML services on Kubernetes clusters and Terraform modules "
                "for reproducible cloud infrastructure delivery."
            ),
            fields={},
        )
        res_nice_two = run_criteria_and_semantic_match(parsed_partial_nice, jd_nice_only, use_semantic=False)
        self.assertIsNone(res_nice_two["criteria_summary"]["must_have_ratio"])
        self.assertEqual(res_nice_two["criteria_summary"]["overall_ratio"], round(2 / 3, 4))
        self.assertEqual(res_nice_two["match_band"], "Good Match")

        # (must=[], nice=[]) must set both ratios to None and score via text/semantic signals
        jd_no_criteria = JobPosting(
            jd_id="empty_criteria_jd",
            title="Applied NLP & PyTorch Engineer",
            lang="en",
            is_structured=True,
            raw_jd_text=(
                "Applied NLP & PyTorch Engineer building Transformers pipelines, FastAPI REST API "
                "inference microservices, and reproducible Docker deployments."
            ),
            must_have_skills=[],
            nice_to_have_skills=[],
        )
        res_empty_crit_tfidf = run_criteria_and_semantic_match(
            parsed_long, jd_no_criteria, use_semantic=False
        )
        self.assertIsNone(res_empty_crit_tfidf["criteria_summary"]["must_have_ratio"])
        self.assertIsNone(res_empty_crit_tfidf["criteria_summary"]["overall_ratio"])
        self.assertIn(res_empty_crit_tfidf["match_band"], {"Strong Match", "Good Match"})

        class _HighProbReranker:
            model_name = "mock/qwen3-reranker"

            def score_pairs(self, pairs, instruction=None, batch_size=4):
                return [{"logit": 2.4, "prob": 0.9168} for _ in pairs]

        res_empty_crit_sem = run_criteria_and_semantic_match(
            parsed_long, jd_no_criteria, use_semantic=True, reranker=_HighProbReranker()
        )
        self.assertIsNone(res_empty_crit_sem["criteria_summary"]["must_have_ratio"])
        self.assertIsNone(res_empty_crit_sem["criteria_summary"]["overall_ratio"])
        self.assertEqual(res_empty_crit_sem["match_band"], "Strong Match")

        # Short recovered text (< 100 chars) must still require manual review
        parsed_short = ParsedProfileResult(
            profile_id="workday_taleo_class",
            label="Workday Class",
            lang="en",
            engine_used="NONE",
            recovered_text="PyTorch Docker",
            fields={},
        )
        res_short = run_criteria_and_semantic_match(parsed_short, jd_no_criteria, use_semantic=False)
        self.assertEqual(res_short["match_band"], "Needs Manual Review")

    @unittest.skipUnless(
        _qwen3_reranker_weights_available(),
        "Requires torch, transformers, and locally cached Qwen/Qwen3-Reranker-0.6B weights",
    )
    def test_qwen3_reranker_real_gpu_inference(self):
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.matching.corpus import JobPosting
        from ats_sim.matching.criteria_semantic import (
            QwenReranker,
            run_criteria_and_semantic_match,
        )

        jd_text = (
            "Machine Learning Engineer — NLP & RAG. Required: Python, PyTorch, Hugging Face Transformers, "
            "Retrieval-Augmented Generation (RAG), and Docker."
        )
        ml_doc = (
            "Machine Learning Engineer with production experience building Retrieval-Augmented Generation (RAG) "
            "systems in Python, PyTorch, Hugging Face Transformers, and Docker."
        )
        chef_doc = (
            "Executive Pastry Chef with 8 years of experience managing bakery kitchens, sourdough fermentation, "
            "viennoiserie laminating, and seasonal dessert menus."
        )

        reranker = QwenReranker(local_files_only=True)
        try:
            formatted = reranker.format_prompt("ML query", "PyTorch doc", "Judge match")
            self.assertIn("<|im_start|>system\n", formatted)
            self.assertIn("<Instruct>: Judge match\n<Query>: ML query\n<Document>: PyTorch doc<|im_end|>", formatted)
            self.assertTrue(formatted.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n"))

            scores = reranker.score_pairs([(jd_text, ml_doc), (jd_text, chef_doc)])
            self.assertEqual(len(scores), 2)
            ml_prob = scores[0]["prob"]
            chef_prob = scores[1]["prob"]
            self.assertGreater(ml_prob, 0.0)
            self.assertLess(ml_prob, 1.0)
            self.assertGreater(chef_prob, 0.0)
            self.assertLess(chef_prob, 1.0)
            self.assertGreater(ml_prob, chef_prob)

            # Verify end-to-end integration sharing the loaded QwenReranker instance
            jd = JobPosting(
                jd_id="gpu_smoke_jd",
                title="NLP & RAG Engineer",
                lang="en",
                is_structured=True,
                raw_jd_text=jd_text,
                must_have_skills=["PyTorch", "RAG", "Kubernetes"],
                nice_to_have_skills=["Docker"],
            )
            parsed = ParsedProfileResult(
                profile_id="greenhouse_ashby_class",
                label="Greenhouse Class",
                lang="en",
                engine_used="pymupdf_blocks",
                recovered_text=ml_doc,
                fields={},
            )
            res = run_criteria_and_semantic_match(
                parsed, jd, use_semantic=True, reranker=reranker
            )
            self.assertEqual(res["semantic_status"], "OK")
            self.assertEqual(res["semantic_model"], ats_sim.DEFAULT_RERANKER_MODEL)
            self.assertIsNotNone(res["semantic_prob"])
            self.assertGreater(res["semantic_prob"], 0.0)
            self.assertLess(res["semantic_prob"], 1.0)
            self.assertIsInstance(res["semantic_logit"], float)

            by_req = {row["requirement"]: row for row in res["criteria_matrix"]}
            self.assertEqual(by_req["PyTorch"]["status"], "Meets")
            self.assertIsInstance(by_req["PyTorch"]["rerank_prob"], float)
            self.assertGreater(by_req["PyTorch"]["rerank_prob"], 0.0)
            self.assertLess(by_req["PyTorch"]["rerank_prob"], 1.0)
            self.assertEqual(by_req["Kubernetes"]["status"], "Missing")
            self.assertIsNone(by_req["Kubernetes"]["evidence_span"])
            self.assertIsNone(by_req["Kubernetes"]["rerank_prob"])
        finally:
            reranker.release()

        with self.assertRaises(RuntimeError):
            reranker.score_pairs([(jd_text, ml_doc)])


class TestCLIReporterE2E(unittest.TestCase):
    """Verify reporter diagnostics, CLI flags, --jd modes, and full E2E execution."""

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_cli_runs_end_to_end_on_real_pdfs_no_semantic(self):
        import json

        from ats_sim import cli

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            argv = [
                "--lang",
                "both",
                "--blog-root",
                str(DEFAULT_BLOG_ROOT),
                "--out-dir",
                str(out_dir),
                "--no-semantic",
            ]
            if not _java_jars_ready():
                argv.extend(["--no-java", "--skip-download"])

            exit_code = cli.main(argv)
            self.assertEqual(exit_code, 0)

            expected_files = (
                "ats_report_en.md",
                "ats_report_en.json",
                "ats_report_tr.md",
                "ats_report_tr.json",
            )
            for fname in expected_files:
                fpath = out_dir / fname
                self.assertTrue(fpath.is_file(), f"Expected report file missing: {fpath}")
                self.assertGreater(fpath.stat().st_size, 500, f"Report file too small: {fpath}")

            required_extractors = (
                "pdfbox_raw",
                "pdfbox_sorted",
                "tika_xml",
                "pdftotext_layout",
                "pymupdf_blocks",
                "pdfminer_default",
                "pdf_structure",
            )
            required_profiles = (
                "workday_taleo_class",
                "tr_kariyer_hrpeak_class",
                "textkernel_lever_class",
                "greenhouse_ashby_class",
            )

            for lang, expected_jd_count in (("en", 6), ("tr", 4)):
                payload = json.loads((out_dir / f"ats_report_{lang}.json").read_text(encoding="utf-8"))
                self.assertEqual(payload["lang"], lang)
                self.assertIn("pdf_structure", payload)
                self.assertEqual(payload["pdf_structure"]["status"], "OK")

                for eng in required_extractors:
                    self.assertIn(eng, payload["extractors"], msg=f"Missing extractor {eng} in {lang}")
                    if _java_jars_ready():
                        self.assertEqual(payload["extractors"][eng]["status"], "OK")
                        if eng != "pdf_structure":
                            self.assertIsInstance(payload["extractors"][eng]["token_recall"], float)
                            self.assertGreater(payload["extractors"][eng]["token_recall"], 0.8)

                for prof_id in required_profiles:
                    self.assertIn(prof_id, payload["profiles"], msg=f"Missing profile {prof_id} in {lang}")
                    self.assertTrue(payload["profiles"][prof_id]["field_statuses"])

                self.assertEqual(len(payload["jd_matches"]), expected_jd_count)
                for jd_entry in payload["jd_matches"]:
                    self.assertTrue(jd_entry["is_structured"])
                    self.assertEqual(jd_entry["pool_size"], 16)
                    for prof_match in jd_entry["profiles"].values():
                        self.assertEqual(prof_match["semantic_status"], "SKIPPED")
                        self.assertIsNone(prof_match["semantic_prob"])
                        self.assertIsInstance(prof_match["boolean_results"], dict)
                        self.assertIsInstance(prof_match["knockout_results"], dict)
                        self.assertGreaterEqual(prof_match["bm25"]["exact"]["rank"], 1)

                self.assertTrue(payload["findings"])
                priority_ranks = [{"P0": 0, "P1": 1, "P2": 2}.get(f["priority"], 99) for f in payload["findings"]]
                self.assertEqual(priority_ranks, sorted(priority_ranks))
                by_finding_id = {f["id"]: f for f in payload["findings"]}
                self.assertNotIn("multi_column_layout_merges", by_finding_id)
                self.assertNotIn("hidden_or_unannotated_links", by_finding_id)
                self.assertIn("downstream_boolean_knockout_and_skill_gaps", by_finding_id)
                for banned_key in ("ats_score", "overall_score", "percentage_score"):
                    self.assertNotIn(banned_key, payload)

                md_text = (out_dir / f"ats_report_{lang}.md").read_text(encoding="utf-8")
                for expected_section in (
                    "PDF Yapısal Sağlık",
                    "Çıkarma Motor",
                    "4 ATS Sınıfı",
                    "Gerçek İlan Benchmark",
                    "Kök Neden",
                ):
                    self.assertIn(expected_section, md_text)
                for banned_placeholder in ("TODO", "TBD", "PLACEHOLDER", "|  |"):
                    self.assertNotIn(banned_placeholder, md_text)
                for eng in required_extractors:
                    self.assertIn(eng, md_text)
                for prof_id in required_profiles:
                    self.assertIn(prof_id, md_text)

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_cli_custom_txt_jd_mode(self):
        import json

        from ats_sim import cli

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            jd_file = tmp_path / "custom_nlp_role.txt"
            jd_file.write_text(
                "Applied NLP Engineer\n"
                "Build RAG pipelines with Python, PyTorch, Hugging Face Transformers, and Docker.\n",
                encoding="utf-8",
            )
            out_dir = tmp_path / "reports"

            exit_code = cli.main(
                [
                    "--lang",
                    "en",
                    "--blog-root",
                    str(DEFAULT_BLOG_ROOT),
                    "--jd",
                    str(jd_file),
                    "--out-dir",
                    str(out_dir),
                    "--no-semantic",
                    "--no-java",
                ]
            )
            self.assertEqual(exit_code, 0)

            payload = json.loads((out_dir / "ats_report_en.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["extractors"]["pdfbox_raw"]["status"], "SKIPPED")
            self.assertIsNone(payload["extractors"]["pdfbox_raw"]["token_recall"])
            self.assertIsNone(payload["extractors"]["pdfbox_raw"]["reading_order_inversions"])

            custom_matches = payload.get("custom_jd_matches") or []
            self.assertEqual(len(custom_matches), 1)
            custom_jd = custom_matches[0]
            self.assertEqual(custom_jd["jd_id"], "custom_custom_nlp_role")
            self.assertFalse(custom_jd["is_structured"])
            self.assertTrue(custom_jd["profiles"])
            for prof_match in custom_jd["profiles"].values():
                self.assertEqual(prof_match["boolean_results"], "N/A")
                self.assertEqual(prof_match["knockout_results"], "N/A")
                self.assertEqual(prof_match["criteria_matrix"], "N/A")
                self.assertEqual(prof_match["criteria_summary"], "N/A")
                self.assertGreater(prof_match["tfidf_cosine"], 0.0)
                self.assertGreaterEqual(prof_match["bm25"]["exact"]["rank"], 1)

            md_text = (out_dir / "ats_report_en.md").read_text(encoding="utf-8")
            self.assertIn("Özel İlan", md_text)
            self.assertIn("Applied NLP Engineer", md_text)
            self.assertIn("SKIPPED", md_text)

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_cli_custom_json_jd_with_spaces_in_filename(self):
        import json

        from ats_sim import cli

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            jd_file = tmp_path / "custom role with spaces.json"
            jd_file.write_text(
                json.dumps(
                    {
                        "title": "MLOps & NLP Engineer",
                        "raw_jd_text": "Hiring engineer skilled in Python, PyTorch, RAG, Docker, and Kubernetes.",
                        "must_have_skills": ["Python", "PyTorch", "RAG", "Docker", "Kubernetes"],
                        "nice_to_have_skills": ["FastAPI"],
                        "boolean_queries": ["Python AND PyTorch AND Docker"],
                        "knockout_rules": {
                            "min_experience_months": 3,
                            "requires_degree": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            out_dir = tmp_path / "reports"

            exit_code = cli.main(
                [
                    "--lang",
                    "en",
                    "--blog-root",
                    str(DEFAULT_BLOG_ROOT),
                    "--jd",
                    str(jd_file),
                    "--out-dir",
                    str(out_dir),
                    "--no-semantic",
                    "--no-java",
                ]
            )
            self.assertEqual(exit_code, 0)

            payload = json.loads((out_dir / "ats_report_en.json").read_text(encoding="utf-8"))
            custom_matches = payload.get("custom_jd_matches") or []
            self.assertEqual(len(custom_matches), 1)
            custom_jd = custom_matches[0]
            self.assertEqual(custom_jd["jd_id"], "custom_custom role with spaces")
            self.assertTrue(custom_jd["is_structured"])
            for prof_match in custom_jd["profiles"].values():
                self.assertIsInstance(prof_match["boolean_results"], dict)
                self.assertIsInstance(prof_match["knockout_results"], dict)
                self.assertIsInstance(prof_match["criteria_matrix"], list)

    def test_reporter_gates_skipped_error_metrics_without_zeros(self):
        from ats_sim.analyzers.integrity import IntegrityReport
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.extractors.base import ExtractionResult, error_result, skipped_result
        from ats_sim.ground_truth import load_ground_truth
        from ats_sim.reporter import build_simulation_report, render_markdown_report

        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        extractions = {
            "pdfbox_raw": skipped_result("pdfbox_raw", "Java skipped via --no-java"),
            "tika_xml": error_result("tika_xml", "Simulated Tika crash"),
            "pymupdf_blocks": ExtractionResult(
                engine="pymupdf_blocks",
                status="OK",
                raw_text="Nazmi Yücel Çan\nPyTorch Docker",
                lines=["Nazmi Yücel Çan", "PyTorch Docker"],
            ),
            "pdf_structure": ExtractionResult(
                engine="pdf_structure",
                status="OK",
                raw_text="Nazmi Yücel Çan",
                lines=["Nazmi Yücel Çan"],
                metadata={
                    "page_count": 1,
                    "pdfinfo": {"Tagged": "yes"},
                    "pdffonts": [],
                    "font_count": 0,
                    "encodings": [],
                    "has_identity_h": False,
                    "all_fonts_embedded": False,
                    "all_fonts_subset": False,
                    "all_fonts_unicode": False,
                    "image_count": 0,
                    "text_char_count": 15,
                    "non_whitespace_char_count": 13,
                    "image_to_text_ratio": 0.0,
                    "is_scanned_like": False,
                    "annot_link_count": 0,
                },
                tags={"tagged": True, "has_struct_tree_root": True, "marked": True, "lang": "en", "node_count": 5, "tag_counts": {}},
            ),
        }
        integrity_reports = {
            "pdfbox_raw": IntegrityReport(engine="pdfbox_raw", status="SKIPPED", error="Java skipped via --no-java"),
            "tika_xml": IntegrityReport(engine="tika_xml", status="ERROR", error="Simulated Tika crash"),
            "pymupdf_blocks": IntegrityReport(
                engine="pymupdf_blocks",
                status="OK",
                token_recall=0.75,
                reading_order_inversions=1,
            ),
            "pdf_structure": IntegrityReport(
                engine="pdf_structure",
                status="OK",
                token_recall=0.5,
                reading_order_inversions=0,
            ),
        }
        profile_results = {
            "greenhouse_ashby_class": ParsedProfileResult(
                profile_id="greenhouse_ashby_class",
                label="Greenhouse / Ashby Class",
                lang="en",
                engine_used="pymupdf_blocks",
                recovered_text="Nazmi Yücel Çan\nPyTorch Docker",
                field_statuses={"name": {"status": "Matched", "extracted": "Nazmi Yücel Çan", "expected": "Nazmi Yücel Çan", "reason": "ok"}},
            )
        }

        report = build_simulation_report(
            lang="en",
            pdf_path=DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf",
            blog_root=DEFAULT_BLOG_ROOT,
            ground_truth=gt_en,
            extractions=extractions,
            integrity_reports=integrity_reports,
            profile_results=profile_results,
            jd_results=[],
        )

        self.assertIsNone(report["extractors"]["pdfbox_raw"]["token_recall"])
        self.assertIsNone(report["extractors"]["pdfbox_raw"]["reading_order_inversions"])
        self.assertIsNone(report["extractors"]["tika_xml"]["token_recall"])
        self.assertIsNone(report["extractors"]["tika_xml"]["reading_order_inversions"])
        self.assertEqual(report["extractors"]["pymupdf_blocks"]["token_recall"], 0.75)

        md = render_markdown_report(report)
        for line in md.splitlines():
            if "| `pdfbox_raw`" in line or "| pdfbox_raw" in line:
                self.assertIn("SKIPPED", line)
                self.assertNotIn("0.00", line)
                self.assertNotIn("%0", line)
            if "| `tika_xml`" in line or "| tika_xml" in line:
                self.assertIn("ERROR", line)
                self.assertNotIn("0.00", line)
                self.assertNotIn("%0", line)

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_cli_shares_single_qwen_reranker_and_releases_in_finally(self):
        from ats_sim import cli

        instances = []

        class _FakeReranker:
            model_name = "Qwen/Qwen3-Reranker-0.6B"

            def __init__(self, *args, **kwargs):
                self.released = False
                self.pair_calls = 0
                instances.append(self)

            def score_pairs(self, pairs, instruction=None, batch_size=4):
                self.pair_calls += 1
                return [{"logit": 1.2, "prob": 0.7685} for _ in pairs]

            def release(self):
                self.released = True

        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch("ats_sim.cli.is_reranker_available", return_value=(True, None)),
                patch("ats_sim.cli.QwenReranker", side_effect=lambda *a, **kw: _FakeReranker(*a, **kw)),
            ):
                exit_code = cli.main(
                    [
                        "--lang",
                        "en",
                        "--blog-root",
                        str(DEFAULT_BLOG_ROOT),
                        "--out-dir",
                        tmpdir,
                        "--no-java",
                    ]
                )
            self.assertEqual(exit_code, 0)
            self.assertEqual(len(instances), 1)
            self.assertTrue(instances[0].released)
            self.assertGreater(instances[0].pair_calls, 1)

            # Verify release() runs even when downstream matching raises mid-run
            instances.clear()
            with (
                patch("ats_sim.cli.is_reranker_available", return_value=(True, None)),
                patch("ats_sim.cli.QwenReranker", side_effect=lambda *a, **kw: _FakeReranker(*a, **kw)),
                patch("ats_sim.cli.run_criteria_and_semantic_match", side_effect=RuntimeError("boom")),
            ):
                with self.assertRaises(RuntimeError):
                    cli.main(
                        [
                            "--lang",
                            "en",
                            "--blog-root",
                            str(DEFAULT_BLOG_ROOT),
                            "--out-dir",
                            tmpdir,
                            "--no-java",
                        ]
                    )
            self.assertEqual(len(instances), 1)
            self.assertTrue(instances[0].released)

    def test_cli_module_entrypoint_help_and_missing_pdf_nonzero(self):
        import subprocess
        import sys

        from ats_sim import cli

        repo_root = Path(__file__).resolve().parent.parent
        proc = subprocess.run(
            [sys.executable, "-m", "ats_sim", "--help"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("--blog-root", proc.stdout)
        self.assertIn("--no-semantic", proc.stdout)

        with tempfile.TemporaryDirectory() as tmpdir:
            rc = cli.main(
                [
                    "--lang",
                    "en",
                    "--pdf",
                    str(Path(tmpdir) / "does_not_exist.pdf"),
                    "--out-dir",
                    tmpdir,
                    "--no-semantic",
                    "--no-java",
                ]
            )
            self.assertNotEqual(rc, 0)

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_cli_reranker_unavailable_or_oom_syncs_use_semantic_and_marks_skipped(self):
        import json

        from ats_sim import cli

        with tempfile.TemporaryDirectory() as tmpdir:
            out_unavail = Path(tmpdir) / "unavail"
            with (
                patch("ats_sim.cli.is_reranker_available", return_value=(False, "missing")),
                patch("ats_sim.matching.criteria_semantic.is_reranker_available") as mock_crit_avail,
                patch("ats_sim.matching.criteria_semantic.QwenReranker") as mock_crit_qwen,
            ):
                exit_code = cli.main(
                    [
                        "--lang",
                        "en",
                        "--blog-root",
                        str(DEFAULT_BLOG_ROOT),
                        "--out-dir",
                        str(out_unavail),
                        "--no-java",
                    ]
                )
            self.assertEqual(exit_code, 0)
            mock_crit_avail.assert_not_called()
            mock_crit_qwen.assert_not_called()
            payload_unavail = json.loads((out_unavail / "ats_report_en.json").read_text(encoding="utf-8"))
            self.assertFalse(payload_unavail["semantic_config"]["enabled"])
            self.assertEqual(payload_unavail["semantic_config"]["reason"], "missing")
            for jd_entry in payload_unavail["jd_matches"]:
                for prof_match in jd_entry["profiles"].values():
                    self.assertEqual(prof_match["semantic_status"], "SKIPPED")
                    self.assertIsNone(prof_match["semantic_prob"])

            out_oom = Path(tmpdir) / "oom"
            with (
                patch("ats_sim.cli.is_reranker_available", return_value=(True, None)),
                patch("ats_sim.cli.QwenReranker", side_effect=RuntimeError("OOM")),
                patch("ats_sim.matching.criteria_semantic.is_reranker_available") as mock_crit_avail,
                patch("ats_sim.matching.criteria_semantic.QwenReranker") as mock_crit_qwen,
            ):
                exit_code = cli.main(
                    [
                        "--lang",
                        "en",
                        "--blog-root",
                        str(DEFAULT_BLOG_ROOT),
                        "--out-dir",
                        str(out_oom),
                        "--no-java",
                    ]
                )
            self.assertEqual(exit_code, 0)
            mock_crit_avail.assert_not_called()
            mock_crit_qwen.assert_not_called()
            payload_oom = json.loads((out_oom / "ats_report_en.json").read_text(encoding="utf-8"))
            self.assertFalse(payload_oom["semantic_config"]["enabled"])
            self.assertIn("OOM", payload_oom["semantic_config"]["reason"])
            for jd_entry in payload_oom["jd_matches"]:
                for prof_match in jd_entry["profiles"].values():
                    self.assertEqual(prof_match["semantic_status"], "SKIPPED")
                    self.assertIsNone(prof_match["semantic_prob"])

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_findings_strictly_reflect_observed_run_state(self):
        import json

        from ats_sim import cli
        from ats_sim.analyzers.integrity import IntegrityReport
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.extractors.base import ExtractionResult, skipped_result
        from ats_sim.ground_truth import load_ground_truth
        from ats_sim.reporter import build_simulation_report

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            jd_file = tmp_path / "custom_data_platform.json"
            jd_file.write_text(
                json.dumps(
                    {
                        "title": "Data Platform Engineer",
                        "raw_jd_text": "Seeking engineer experienced with Scala, Apache Spark, Kafka, and Python.",
                        "must_have_skills": ["Scala", "Apache Spark", "Kafka"],
                        "nice_to_have_skills": ["Python"],
                        "boolean_queries": ["Scala AND Kafka"],
                        "knockout_rules": {"requires_degree": True},
                    }
                ),
                encoding="utf-8",
            )
            out_dir = tmp_path / "reports"

            defect_pdf = _build_legacy_defect_pdf(tmp_path / "defect_finding3.pdf", lang="en")
            with patch("ats_sim.cli.get_builtin_jds", return_value=[]):
                exit_code = cli.main(
                    [
                        "--lang",
                        "en",
                        "--pdf",
                        str(defect_pdf),
                        "--blog-root",
                        str(DEFAULT_BLOG_ROOT),
                        "--jd",
                        str(jd_file),
                        "--out-dir",
                        str(out_dir),
                        "--no-semantic",
                        "--no-java",
                    ]
                )
            self.assertEqual(exit_code, 0)

            payload = json.loads((out_dir / "ats_report_en.json").read_text(encoding="utf-8"))
            by_id = {f["id"]: f for f in payload["findings"]}

            # Finding #3: --no-java must exclude pdfbox_sorted and include only OK engines
            self.assertIn("hidden_or_unannotated_links", by_id)
            f3 = by_id["hidden_or_unannotated_links"]
            self.assertNotIn("pdfbox_sorted", f3["affected_engines"])
            self.assertTrue(f3["affected_engines"])
            for eng in f3["affected_engines"]:
                self.assertEqual(payload["extractors"][eng]["status"], "OK")

            # Finding #6: custom JD without Kubernetes / 4 months must not inject hardcoded claims
            self.assertIn("downstream_boolean_knockout_and_skill_gaps", by_id)
            f6 = by_id["downstream_boolean_knockout_and_skill_gaps"]
            f6_text = " ".join(
                [f6["title"], f6["observed_evidence"], f6["root_cause"], f6["recommended_fix"]]
            )
            self.assertIn("Scala", f6_text)
            self.assertIn("Apache Spark", f6_text)
            for forbidden in (
                "Kubernetes",
                "AWS",
                "PostgreSQL",
                "pytest",
                "4 aylık staj",
                "4 months",
                "Hugging Face",
                "ONNX Runtime",
                "Exact Boolean",
            ):
                self.assertNotIn(forbidden, f6_text)
            self.assertNotIn("Deneyim Süresi", f6["title"])

        # Direct reporter check for absent Producer fallback, custom Producer, and boolean-only Finding #6
        gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
        extractions = {
            "pdfbox_sorted": skipped_result("pdfbox_sorted", "Java skipped"),
            "pymupdf_blocks": ExtractionResult(
                engine="pymupdf_blocks",
                status="OK",
                raw_text="Nazmi Yücel Çan\nRust",
                lines=["Nazmi Yücel Çan", "Rust"],
                metadata={},
            ),
            "pdf_structure": ExtractionResult(
                engine="pdf_structure",
                status="OK",
                raw_text="Nazmi Yücel Çan",
                lines=["Nazmi Yücel Çan"],
                metadata={
                    "page_count": 1,
                    "pdfinfo": {"Tagged": "yes"},
                    "pdffonts": [],
                    "font_count": 1,
                    "encodings": ["Identity-H"],
                    "has_identity_h": True,
                    "all_fonts_embedded": True,
                    "all_fonts_subset": True,
                    "all_fonts_unicode": True,
                    "image_count": 0,
                    "text_char_count": 20,
                    "non_whitespace_char_count": 18,
                    "image_to_text_ratio": 0.0,
                    "is_scanned_like": False,
                    "annot_link_count": 0,
                },
                tags={"tagged": True, "has_struct_tree_root": True, "marked": True, "lang": "en", "node_count": 5, "tag_counts": {}},
            ),
        }
        integrity_reports = {
            "pdfbox_sorted": IntegrityReport(engine="pdfbox_sorted", status="SKIPPED", error="Java skipped"),
            "pymupdf_blocks": IntegrityReport(
                engine="pymupdf_blocks",
                status="OK",
                token_recall=0.8,
                hidden_link_urls=["https://github.com/N4YuC4"],
                missing_annotation_urls=["https://github.com/N4YuC4"],
            ),
            "pdf_structure": IntegrityReport(engine="pdf_structure", status="OK", token_recall=0.5),
        }
        profile_results = {
            "greenhouse_ashby_class": ParsedProfileResult(
                profile_id="greenhouse_ashby_class",
                label="Greenhouse / Ashby Class",
                lang="en",
                engine_used="pymupdf_blocks",
                recovered_text="Nazmi Yücel Çan\nRust",
                field_statuses={"links": {"status": "Corrupted"}},
            )
        }
        boolean_only_jds = [
            {
                "jd_id": "custom_bool_only",
                "title": "Systems Role",
                "lang": "en",
                "is_custom": True,
                "is_structured": True,
                "pool_size": 2,
                "profiles": {
                    "greenhouse_ashby_class": {
                        "engine_used": "pymupdf_blocks",
                        "recovered_text_chars": 20,
                        "bm25": {"exact": {"rank": 1, "total_pool": 2, "candidate_score": 1.0}, "stemmed": {"rank": 1, "total_pool": 2, "candidate_score": 1.0}},
                        "boolean_results": {
                            "total_queries": 1,
                            "exact_passed_count": 0,
                            "stemmed_taxonomy_passed_count": 1,
                            "per_query": [
                                {
                                    "query": "Systems AND Rust",
                                    "exact_passed": False,
                                    "exact_missing": ["Systems"],
                                    "stemmed_taxonomy_passed": True,
                                    "stemmed_taxonomy_missing": [],
                                }
                            ],
                        },
                        "knockout_results": {"overall_status": "PASS", "checks": {}, "failed_reasons": [], "unknown_reasons": []},
                        "criteria_matrix": [{"requirement": "Rust", "tier": "must_have", "status": "Exact", "evidence_span": "Rust", "rerank_prob": None}],
                    }
                },
            }
        ]

        rep_no_prod = build_simulation_report(
            lang="en",
            pdf_path=DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf",
            blog_root=DEFAULT_BLOG_ROOT,
            ground_truth=gt_en,
            extractions=extractions,
            integrity_reports=integrity_reports,
            profile_results=profile_results,
            jd_results=boolean_only_jds,
        )
        by_id_no_prod = {f["id"]: f for f in rep_no_prod["findings"]}
        self.assertNotIn("WeasyPrint", by_id_no_prod["hidden_or_unannotated_links"]["root_cause"])
        self.assertIn("PDF üreticisi", by_id_no_prod["hidden_or_unannotated_links"]["root_cause"])
        self.assertNotIn("WeasyPrint", by_id_no_prod["pdf_structure_and_font_encoding"]["root_cause"])
        self.assertIn("PDF üreticisi", by_id_no_prod["pdf_structure_and_font_encoding"]["root_cause"])
        f6_bool = by_id_no_prod["downstream_boolean_knockout_and_skill_gaps"]
        f6_bool_text = " ".join([f6_bool["title"], f6_bool["observed_evidence"], f6_bool["root_cause"], f6_bool["recommended_fix"]])
        self.assertIn("Systems", f6_bool_text)
        self.assertNotIn("Kubernetes", f6_bool_text)
        self.assertNotIn("4 aylık staj", f6_bool_text)
        self.assertNotIn("Deneyim Süresi", f6_bool["title"])
        self.assertNotIn("Zorunlu Kriter", f6_bool["title"])

        extractions["pdf_structure"].metadata["pdfinfo"]["Producer"] = "CustomPDF 2.1"
        rep_custom_prod = build_simulation_report(
            lang="en",
            pdf_path=DEFAULT_BLOG_ROOT / "docs/Nazmi-Yucel-Can_CV_EN.pdf",
            blog_root=DEFAULT_BLOG_ROOT,
            ground_truth=gt_en,
            extractions=extractions,
            integrity_reports=integrity_reports,
            profile_results=profile_results,
            jd_results=boolean_only_jds,
        )
        by_id_custom_prod = {f["id"]: f for f in rep_custom_prod["findings"]}
        self.assertIn("CustomPDF 2.1", by_id_custom_prod["hidden_or_unannotated_links"]["root_cause"])
        self.assertNotIn("WeasyPrint", by_id_custom_prod["hidden_or_unannotated_links"]["root_cause"])
        self.assertIn("CustomPDF 2.1", by_id_custom_prod["pdf_structure_and_font_encoding"]["root_cause"])
        self.assertNotIn("WeasyPrint", by_id_custom_prod["pdf_structure_and_font_encoding"]["root_cause"])

    @unittest.skipUnless(shutil.which("pdftotext") is not None, "pdftotext not available")
    def test_final_wave_reporter_tr_affected_profiles_en_no_turkish_leak_custom_pdf_and_none_ratios(self):
        import json
        import pymupdf

        from ats_sim import cli
        from ats_sim.analyzers.integrity import IntegrityReport
        from ats_sim.analyzers.profiles import ParsedProfileResult
        from ats_sim.extractors.base import ExtractionResult
        from ats_sim.ground_truth import load_ground_truth
        from ats_sim.reporter import build_simulation_report, render_markdown_report

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # 1. Live EN and TR reports: EN Finding #4 has zero Turkish heading leakage; TR Finding #2 has non-empty affected_profiles
            default_out = tmp_path / "default_reports"
            argv_both = [
                "--lang",
                "both",
                "--blog-root",
                str(DEFAULT_BLOG_ROOT),
                "--out-dir",
                str(default_out),
                "--no-semantic",
            ]
            if not _java_jars_ready():
                argv_both.extend(["--no-java", "--skip-download"])
            self.assertEqual(cli.main(argv_both), 0)

            en_report = json.loads((default_out / "ats_report_en.json").read_text(encoding="utf-8"))
            tr_report = json.loads((default_out / "ats_report_tr.json").read_text(encoding="utf-8"))

            tr_by_id = {f["id"]: f for f in tr_report["findings"]}
            self.assertNotIn("multi_column_layout_merges", tr_by_id)

            en_by_id = {f["id"]: f for f in en_report["findings"]}
            self.assertNotIn("multi_column_layout_merges", en_by_id)
            self.assertIn("non_standard_headings_and_inline_languages", en_by_id)
            en_f4 = en_by_id["non_standard_headings_and_inline_languages"]
            en_f4_text = " ".join(
                [en_f4["title"], en_f4["observed_evidence"], en_f4["root_cause"], en_f4["recommended_fix"]]
            )
            for expected_en_term in ("PROJECTS", "PUBLICATIONS", "Title at Company"):
                self.assertIn(expected_en_term, en_f4_text)
            for forbidden_tr_term in (
                "YETENEKLER",
                "MESLEKİ DENEYİM",
                "EĞİTİM BİLGİLERİ",
                "DİL BİLGİSİ",
                "TEKNİK PROFİL",
                "PROJELER",
                "YAYINLAR",
                "bünyesinde",
            ):
                self.assertNotIn(forbidden_tr_term, en_f4_text)

            self.assertIn("non_standard_headings_and_inline_languages", tr_by_id)
            tr_f4 = tr_by_id["non_standard_headings_and_inline_languages"]
            tr_f4_text = " ".join([tr_f4["root_cause"], tr_f4["recommended_fix"]])
            self.assertIn("MESLEKİ DENEYİM", tr_f4_text)
            self.assertIn("EĞİTİM BİLGİLERİ", tr_f4_text)
            self.assertIn("bünyesinde", tr_f4_text)

            # 2. Custom --pdf override must NOT hardcode templates/cv_pdf.html or data/cvData.json paths in findings
            custom_pdf = tmp_path / "external_candidate.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            # Two-column header/skills + footer bleed + unlinked pill + non-standard EN heading
            lines_with_coords = [
                (40, 30, "Nazmi Yücel Çan"),
                (40, 50, "Junior Machine Learning Engineer | Türkiye"),
                (40, 70, "yucelcan028@gmail.com"),
                (220, 70, "linkedin.com/in/n4yuc4"),
                (380, 70, "github.com/N4YuC4"),
                (40, 95, "TECHNICAL PROFILE"),
                (40, 115, "Applied ML engineer working with PyTorch, ONNX Runtime, and Docker."),
                (40, 140, "SKILLS"),
                (40, 160, "Programming Languages"),
                (200, 160, "ML & AI Frameworks"),
                (380, 160, "Tools & Deployment"),
                (40, 178, "Python, SQL"),
                (200, 178, "PyTorch, ONNX Runtime"),
                (380, 178, "Docker, Git"),
                (40, 198, "Languages: Turkish (Native), English (Upper-Intermediate)"),
                (40, 222, "PROJECTS"),
                (40, 240, "DocNeedle — Schema-Guided Extraction [GitHub]"),
                (40, 265, "EDUCATION"),
                (40, 285, "B.S. in Information Systems — Burdur Mehmet Akif Ersoy University (GPA: 3.17/4.00)"),
                (40, 305, "Nazmi Yücel Çan – CV"),
                (40, 325, "09/2022 – 06/2026"),
            ]
            for x0, y0, txt in lines_with_coords:
                page.insert_text((x0, y0), txt, fontsize=9)
            doc.save(str(custom_pdf))
            doc.close()

            custom_jd = tmp_path / "empty_must_custom_jd.json"
            custom_jd.write_text(
                json.dumps(
                    {
                        "title": "Applied ML Engineer",
                        "lang": "en",
                        "raw_jd_text": "Seeking Applied ML Engineer skilled in PyTorch, Docker, and Kubernetes.",
                        "must_have_skills": [],
                        "nice_to_have_skills": ["PyTorch", "Kubernetes"],
                        "boolean_queries": ["PyTorch AND Kubernetes"],
                        "knockout_rules": {"min_experience_months": 6, "requires_degree": True},
                    }
                ),
                encoding="utf-8",
            )

            custom_out = tmp_path / "custom_reports"
            with patch("ats_sim.cli.get_builtin_jds", return_value=[]):
                rc = cli.main(
                    [
                        "--lang",
                        "en",
                        "--pdf",
                        str(custom_pdf),
                        "--jd",
                        str(custom_jd),
                        "--blog-root",
                        str(DEFAULT_BLOG_ROOT),
                        "--out-dir",
                        str(custom_out),
                        "--no-semantic",
                        "--no-java",
                    ]
                )
            self.assertEqual(rc, 0)

            custom_report = json.loads((custom_out / "ats_report_en.json").read_text(encoding="utf-8"))
            self.assertTrue(custom_report.get("is_custom_pdf"))
            custom_by_id = {f["id"]: f for f in custom_report["findings"]}
            for fid in (
                "footer_bleed",
                "multi_column_layout_merges",
                "hidden_or_unannotated_links",
                "non_standard_headings_and_inline_languages",
                "missing_phone_number",
                "downstream_boolean_knockout_and_skill_gaps",
            ):
                self.assertIn(fid, custom_by_id, msg=f"Expected finding {fid} on custom PDF fixture")
                fobj = custom_by_id[fid]
                ftext = " ".join(
                    [fobj["title"], fobj["observed_evidence"], fobj["root_cause"], fobj["recommended_fix"]]
                )
                for repo_path in (
                    "templates/cv_pdf.html",
                    "data/cvData.json",
                    "data/tr/cvData.json",
                    "data/translations.json",
                ):
                    self.assertNotIn(repo_path, ftext, msg=f"Custom --pdf finding {fid} leaked {repo_path}")

            custom_md = (custom_out / "ats_report_en.md").read_text(encoding="utf-8")
            self.assertIn("N/A", custom_md)

            # 3. Direct reporter check: None ratios format cleanly as N/A without raising TypeError
            gt_en = load_ground_truth("en", DEFAULT_BLOG_ROOT)
            rep_none_ratios = build_simulation_report(
                lang="en",
                pdf_path=custom_pdf,
                blog_root=DEFAULT_BLOG_ROOT,
                ground_truth=gt_en,
                extractions={
                    "pymupdf_blocks": ExtractionResult(
                        engine="pymupdf_blocks",
                        status="OK",
                        raw_text="Nazmi Yücel Çan\nPyTorch Docker",
                        lines=["Nazmi Yücel Çan", "PyTorch Docker"],
                    )
                },
                integrity_reports={
                    "pymupdf_blocks": IntegrityReport(engine="pymupdf_blocks", status="OK", token_recall=0.5)
                },
                profile_results={
                    "greenhouse_ashby_class": ParsedProfileResult(
                        profile_id="greenhouse_ashby_class",
                        label="Greenhouse / Ashby Class",
                        lang="en",
                        engine_used="pymupdf_blocks",
                        recovered_text="Nazmi Yücel Çan\nPyTorch Docker",
                        field_statuses={"name": {"status": "Matched"}},
                    )
                },
                jd_results=[
                    {
                        "jd_id": "none_ratio_jd",
                        "title": "No Criteria Role",
                        "lang": "en",
                        "is_custom": True,
                        "is_structured": True,
                        "pool_size": 2,
                        "profiles": {
                            "greenhouse_ashby_class": {
                                "engine_used": "pymupdf_blocks",
                                "recovered_text_chars": 30,
                                "bm25": {
                                    "exact": {"rank": 1, "total_pool": 2, "candidate_score": 1.0},
                                    "stemmed": {"rank": 1, "total_pool": 2, "candidate_score": 1.0},
                                },
                                "boolean_results": {"total_queries": 0, "exact_passed_count": 0, "stemmed_taxonomy_passed_count": 0, "per_query": []},
                                "knockout_results": {"overall_status": "PASS", "checks": {}, "failed_reasons": [], "unknown_reasons": []},
                                "tfidf_cosine": 0.4,
                                "semantic_status": "SKIPPED",
                                "semantic_prob": None,
                                "criteria_matrix": [],
                                "criteria_summary": {
                                    "must_have_total": 0,
                                    "must_have_meets": 0,
                                    "must_have_partial": 0,
                                    "must_have_missing": 0,
                                    "nice_to_have_total": 0,
                                    "nice_to_have_meets": 0,
                                    "nice_to_have_partial": 0,
                                    "nice_to_have_missing": 0,
                                    "must_have_ratio": None,
                                    "overall_ratio": None,
                                },
                                "match_band": "Strong Match",
                                "match_band_basis": "no criteria",
                            }
                        },
                    }
                ],
            )
            rendered_none = render_markdown_report(rep_none_ratios)
            self.assertIn("N/A", rendered_none)
            self.assertNotIn("None", rendered_none)


if __name__ == "__main__":
    unittest.main()
