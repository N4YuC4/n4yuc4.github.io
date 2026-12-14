"""Smoke and integration tests for ats_sim."""

import unittest

import ats_sim


class TestPackageSetup(unittest.TestCase):
    """Verify package exports and environment configuration."""

    def test_package_importable(self):
        self.assertTrue(hasattr(ats_sim, "DEFAULT_BLOG_ROOT"))
        self.assertTrue(ats_sim.DEFAULT_BLOG_ROOT.exists())
        self.assertEqual(
            ats_sim.DEFAULT_RERANKER_MODEL,
            "Qwen/Qwen3-Reranker-0.6B",
        )


if __name__ == "__main__":
    unittest.main()
