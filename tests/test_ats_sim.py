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
                "TEKNİK PROFİL\n"
                "Model geliştirme ve Edge AI sistemleri\n"
            ),
            lines=[
                "Nazmi Yücel Çan",
                "EĞİTİM BİLGİLERİ",
                "Burdur Mehmet Akif Ersoy Üniversitesi",
                "Nazmi Yücel Çan – CV",
                "09/2022 – 06/2026",
                "TEKNİK PROFİL",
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

        # pdftotext_layout merges Header & Skills flex columns horizontally;
        # column-preserving engines like pymupdf_blocks & pdftotext_default must not false-positive
        # on single-column skill lines such as "Runtime, llama-cpp-python".
        for reports in (en_reports, tr_reports):
            layout_rep = reports["pdftotext_layout"]
            self.assertEqual(layout_rep.status, "OK")
            self.assertTrue(layout_rep.horizontal_column_merges)
            sections_merged = {item["section"] for item in layout_rep.horizontal_column_merges}
            self.assertTrue(sections_merged & {"header", "skills"})
            self.assertGreater(layout_rep.token_recall, 0.95)
            self.assertEqual(layout_rep.ligature_or_encoding_corruptions, [])
            self.assertEqual(reports["pymupdf_blocks"].horizontal_column_merges, [])
            self.assertEqual(reports["pdftotext_default"].horizontal_column_merges, [])

        # Verify IntegrityReport objects serialize cleanly to JSON for downstream reporting
        import json
        from dataclasses import asdict

        json.dumps({eng: asdict(rep) for eng, rep in en_reports.items()}, ensure_ascii=False)
        json.dumps({eng: asdict(rep) for eng, rep in tr_reports.items()}, ensure_ascii=False)

        # pdftotext_default on TR (and EN) interleaves @bottom-left footer inside education
        tr_default = tr_reports["pdftotext_default"]
        self.assertTrue(
            tr_default.footer_bleed_events or tr_default.reading_order_inversions > 0
        )
        self.assertTrue(tr_default.footer_bleed_events)
        self.assertEqual(tr_default.footer_bleed_events[0]["section"], "education")

        # pdfminer_default on TR reorders sections/skills columns
        self.assertGreater(tr_reports["pdfminer_default"].reading_order_inversions, 0)

        # Link honesty: WeasyPrint dropped flex /Annot URIs, preserving only the DOI link
        pymupdf_en = en_reports["pymupdf_blocks"]
        self.assertIn("https://github.com/N4YuC4/DocNeedle", pymupdf_en.hidden_link_urls)
        self.assertIn("https://github.com/N4YuC4/DocNeedle", pymupdf_en.missing_annotation_urls)
        self.assertNotIn("https://doi.org/10.31202/ecjse.1747013", pymupdf_en.missing_annotation_urls)
        self.assertIn("https://doi.org/10.31202/ecjse.1747013", pymupdf_en.hidden_link_urls)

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
        self.assertGreaterEqual(len(pdfbox_sorted.horizontal_column_merges), 4)
        self.assertEqual(pdfbox_sorted.footer_bleed_events, [])
        self.assertEqual(pdfbox_sorted.ligature_or_encoding_corruptions, [])

        tika_xml = reports["tika_xml"]
        self.assertEqual(tika_xml.status, "OK")
        self.assertGreater(tika_xml.token_recall, 0.95)
        self.assertEqual(tika_xml.reading_order_inversions, 0)
        self.assertEqual(tika_xml.horizontal_column_merges, [])
        self.assertEqual(tika_xml.footer_bleed_events, [])
        self.assertIn("https://github.com/N4YuC4/DocNeedle", tika_xml.hidden_link_urls)
        self.assertIn("https://github.com/N4YuC4/DocNeedle", tika_xml.missing_annotation_urls)
        self.assertNotIn("https://doi.org/10.31202/ecjse.1747013", tika_xml.missing_annotation_urls)

        tika_text = reports["tika_text"]
        self.assertEqual(tika_text.status, "OK")
        self.assertNotIn("https://doi.org/10.31202/ecjse.1747013", tika_text.hidden_link_urls)
        self.assertIn("https://github.com/N4YuC4/DocNeedle", tika_text.hidden_link_urls)


if __name__ == "__main__":
    unittest.main()
