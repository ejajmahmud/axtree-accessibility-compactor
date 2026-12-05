import contextlib
import io
import json
import os
import tempfile
import unittest
from axtree_accessibility_compactor import AXTreeCompactor, Viewport
from axtree_accessibility_compactor.cli import main


class TestAXTreeAccessibilityCompactor(unittest.TestCase):
    def test_prunes_hidden_zero_area_and_offscreen_nodes(self):
        tree = {
            "role": "RootWebArea",
            "name": "App",
            "bounds": [0, 0, 1280, 720],
            "children": [
                {"role": "button", "name": "Visible", "bounds": [20, 20, 100, 30]},
                {"role": "button", "name": "HiddenFlag", "bounds": [20, 60, 100, 30], "hidden": True},
                {"role": "button", "name": "ZeroBox", "bounds": [20, 100, 0, 30]},
                {"role": "button", "name": "Offscreen", "bounds": [1400, 100, 80, 30]},
            ],
        }
        res = AXTreeCompactor(viewport=Viewport(1280, 720)).compact(tree)
        self.assertEqual(res.ref_count, 1)
        self.assertEqual(res.ref_map[1].name, "Visible")
        self.assertEqual(res.ref_map[1].center, (70, 35))

    def test_flattens_decorative_wrappers_and_preserves_refs(self):
        tree = {
            "role": "window",
            "name": "Main",
            "bounds": [0, 0, 800, 600],
            "children": [
                {"role": "generic", "bounds": [0, 0, 800, 600], "children": [
                    {"role": "presentation", "bounds": [10, 10, 400, 200], "children": [
                        {"role": "link", "name": "Docs", "bounds": [20, 20, 60, 24]},
                    ]}
                ]}
            ],
        }
        res = AXTreeCompactor(viewport=Viewport(800, 600)).compact(tree)
        self.assertEqual(res.kept_node_count, 2)
        self.assertNotIn("[generic]", res.compact_text)
        self.assertIn("[ref=1] 'Docs'", res.compact_text)

    def test_deduplicates_matching_child_static_text(self):
        tree = {
            "role": "RootWebArea",
            "name": "Home",
            "bounds": [0, 0, 800, 600],
            "children": [
                {
                    "role": "button",
                    "name": "Submit",
                    "bounds": [10, 10, 80, 30],
                    "children": [{"role": "StaticText", "name": "Submit", "bounds": [15, 15, 70, 20]}],
                },
                {"role": "StaticText", "name": "Note", "bounds": [10, 50, 40, 20]},
                {"role": "StaticText", "name": "Note", "bounds": [60, 50, 40, 20]},
            ],
        }
        res = AXTreeCompactor(viewport=Viewport(800, 600)).compact(tree)
        self.assertEqual(res.compact_text.count("'Submit'"), 1)
        self.assertEqual(res.compact_text.count("'Note'"), 1)

    def test_deterministic_refs_across_runs(self):
        tree = {
            "role": "RootWebArea",
            "name": "Form",
            "bounds": [0, 0, 800, 600],
            "children": [
                {"role": "textbox", "name": "Email", "bounds": [10, 10, 200, 30]},
                {"role": "checkbox", "name": "Agree", "bounds": [10, 50, 20, 20], "checked": True},
            ],
        }
        r1 = AXTreeCompactor().compact(tree)
        r2 = AXTreeCompactor().compact(tree)
        self.assertEqual(r1.compact_text, r2.compact_text)
        self.assertEqual(r1.ref_map[2].states, ("checked",))

    def test_empty_tree_returns_empty_result(self):
        res = AXTreeCompactor().compact({})
        self.assertIsNone(res.root)
        self.assertEqual(res.ref_count, 0)
        self.assertEqual(res.reduction_ratio, 0.0)

    def test_cli_default_and_json_file(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        self.assertIn("[ref=1]", buf.getvalue())

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump({"role": "RootWebArea", "name": "T", "bounds": [0, 0, 500, 500], "children": [
                {"role": "button", "name": "Go", "bounds": [10, 10, 50, 20]}
            ]}, tf)
            path = tf.name
        try:
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--tree-file", path, "--viewport", "500x500", "--format", "json"])
            self.assertEqual(rc2, 0)
            out = json.loads(buf2.getvalue())
            self.assertEqual(out["ref_count"], 1)
        finally:
            os.remove(path)
