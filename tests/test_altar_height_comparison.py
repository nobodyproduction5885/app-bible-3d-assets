"""Hypothesis A/B source-only height comparison: evidence, negative gates and no writes."""
from __future__ import annotations

import copy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from bible3d.cli import main
from bible3d.height_comparison import compare_unreviewed_height, inspect_height_comparison
from bible3d.io import Error, digest, load

ROOT = Path(__file__).resolve().parents[1]
RECIPE_PATH = ROOT / "recipes/bronze-altar.json"
BRIEF_PATH = ROOT / "research/bronze-altar/hypothesis-a.json"
A = load(RECIPE_PATH)
BRIEF = load(BRIEF_PATH)
A_DIGEST = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"


class SourceHeightComparisonTests(unittest.TestCase):
    def test_original_and_conditional_heights_measured_separately(self):
        r = compare_unreviewed_height(A, BRIEF)
        self.assertEqual(r["schema"], "bible3d.altar-height-comparison/1")
        self.assertEqual(r["status"], "PASS")
        self.assertEqual((r["a"]["body_top_m"], r["a"]["horn_top_m"]), (1.3716, 1.5616))
        self.assertEqual((r["b"]["body_top_m"], r["b"]["horn_top_m"]), (1.1816, 1.3716))
        self.assertEqual(r["a"]["recipe_sha256"], A_DIGEST)

    def test_all_fifteen_semantic_parts_report_source_change(self):
        r = compare_unreviewed_height(A, BRIEF)
        rows = r["comparison"]["changed_source_parts"]
        self.assertEqual(r["comparison"]["parts_present_in_both"], 15)
        self.assertEqual(len(rows), 15)
        self.assertEqual(len({row["part_id"] for row in rows}), 15)
        self.assertTrue(all(row["a_geometry_sha256"] != row["b_source_only_geometry_sha256"]
                            for row in rows))

    def test_explicit_height_dependencies_on_each_b_part(self):
        for row in compare_unreviewed_height(A, BRIEF)["comparison"]["changed_source_parts"]:
            self.assertIn("/parameters/total_height_cubits", row["b_parameter_paths"])
            self.assertIn("/parameters/horn_height_m", row["b_parameter_paths"])
            self.assertNotIn("/parameters/body_height_cubits", row["b_parameter_paths"])

    def test_midheight_grid_rings_and_poles_follow_changed_body(self):
        r = compare_unreviewed_height(A, BRIEF)
        self.assertEqual(r["a"]["grating_nominal_z_m"], 0.6858)
        self.assertEqual(r["b"]["grating_nominal_z_m"], 0.5908)
        self.assertEqual(r["a"]["ring_center_z_m"], 0.6858)
        self.assertEqual(r["b"]["ring_center_z_m"], 0.5908)
        self.assertEqual(r["a"]["pole_center_z_m"], 0.6858)
        self.assertEqual(r["b"]["pole_center_z_m"], 0.5908)
        self.assertEqual(r["comparison"]["mechanical_ring_pole_support"], "NOT_ESTABLISHED")

    def test_source_brief_is_only_pinned_reader_observation(self):
        r = compare_unreviewed_height(A, BRIEF)
        self.assertEqual(r["source"]["features"], 8)
        self.assertEqual(r["source"]["observed_reader_text"],
                         "observed_repository_text_not_reader_binding")
        self.assertEqual(r["source"]["b_source_brief"], "NOT_CREATED")
        self.assertFalse(r["source"]["scripture_text_included"])

    def test_no_b_native_model_or_approval_claim(self):
        r = compare_unreviewed_height(A, BRIEF)
        self.assertEqual(r["b"]["candidate_record"], "IN_MEMORY_ONLY_NOT_CHECKED_IN")
        self.assertEqual(r["b"]["blender_model"], "NOT_CREATED")
        self.assertEqual(r["blender_execution"], "NOT_RUN")
        self.assertFalse(r["writes_performed"])
        self.assertEqual(r["review"]["publication"], "NOT_AUTHORIZED")
        for name in ("editorial", "rights", "visual", "consumer"):
            self.assertEqual(r["review"][name], "NOT_ESTABLISHED")

    def test_readonly_files_and_input_objects_preserved(self):
        a0 = RECIPE_PATH.read_bytes()
        b0 = BRIEF_PATH.read_bytes()
        ca, cb = copy.deepcopy(A), copy.deepcopy(BRIEF)
        result = inspect_height_comparison(RECIPE_PATH, BRIEF_PATH)
        self.assertEqual(A, ca)
        self.assertEqual(BRIEF, cb)
        self.assertEqual(digest(A), A_DIGEST)
        self.assertEqual(a0, RECIPE_PATH.read_bytes())
        self.assertEqual(b0, BRIEF_PATH.read_bytes())
        self.assertFalse(result["writes_performed"])

    def test_modified_a_parameter_is_not_a_qualified_baseline(self):
        other = copy.deepcopy(A)
        other["parameters"]["horn_height_m"] = 0.2
        with self.assertRaisesRegex(Error, "PINNED_A_ONLY"):
            compare_unreviewed_height(other, BRIEF)

    def test_renamed_generator_or_hypothesis_is_rejected(self):
        for key, field, value in (
            ("generator", None, "altar.v2"),
            ("interpretation", "id", "altar-hypothesis-b"),
        ):
            with self.subTest(key=key):
                other = copy.deepcopy(A)
                if field is None:
                    other[key] = value
                else:
                    other[key][field] = value
                with self.assertRaises(Error):
                    compare_unreviewed_height(other, BRIEF)

    def test_structurally_valid_but_changed_paraphrase_is_rejected(self):
        bad = copy.deepcopy(BRIEF)
        bad["features"][0]["summary"] += " Illustrative revision, not yet reviewed."
        with self.assertRaisesRegex(Error, "PINNED_A_BRIEF_ONLY"):
            compare_unreviewed_height(A, bad)

    def test_wrong_recipe_baseline_in_source_brief_is_rejected(self):
        bad = copy.deepcopy(BRIEF)
        bad["recipe_sha256"] = "0" * 64
        with self.assertRaisesRegex(Error, "STALE_BASELINE"):
            compare_unreviewed_height(A, bad)

    def test_changed_reader_file_identity_is_rejected(self):
        bad = copy.deepcopy(BRIEF)
        bad["source"]["verse_file_git_blob_sha1"] = "f" * 40
        with self.assertRaisesRegex(Error, "Unsupported exact Reader source"):
            compare_unreviewed_height(A, bad)

    def test_forged_editorial_approval_is_rejected(self):
        bad = copy.deepcopy(BRIEF)
        bad["review"]["editorial"] = "approved"
        with self.assertRaisesRegex(Error, "cannot grant itself"):
            compare_unreviewed_height(A, bad)

    @staticmethod
    def _cli(*args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["evidence", "compare-height", *args])
        return code, json.loads(output.getvalue())

    def test_cli_returns_one_json_without_writing(self):
        a0 = RECIPE_PATH.read_bytes()
        b0 = BRIEF_PATH.read_bytes()
        code, output = self._cli("--recipe", "bronze-altar", "--file", str(BRIEF_PATH))
        self.assertEqual(code, 0)
        self.assertEqual(output["status"], "PASS")
        self.assertEqual(output["comparison"]["parts_present_in_both"], 15)
        self.assertEqual(RECIPE_PATH.read_bytes(), a0)
        self.assertEqual(BRIEF_PATH.read_bytes(), b0)

    def test_cli_forbids_native_saved_run_argument(self):
        code, output = self._cli("--recipe", "bronze-altar", "--file", str(BRIEF_PATH),
                                 "--run", "untrusted/run")
        self.assertEqual(code, 2)
        self.assertEqual(output["status"], "FAIL")
        self.assertIn("refuses --run", output["message"])

    def test_cli_refuses_missing_brief(self):
        code, output = self._cli("--recipe", "bronze-altar")
        self.assertEqual(code, 2)
        self.assertEqual(output["status"], "FAIL")
        self.assertIn("requires the original --file brief", output["message"])


if __name__ == "__main__":
    unittest.main()
