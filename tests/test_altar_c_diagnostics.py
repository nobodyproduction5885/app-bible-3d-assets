"""Read-only Hypothesis C source audit: actual A geometry and explicit non-approval."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from bible3d.altar_c_diagnostics import audit_network_hypothesis_c, inspect_network_hypothesis_c
from bible3d.cli import main
from bible3d.geometry import compile_geometry
from bible3d.io import Error, digest, load

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes/bronze-altar.json"
BRIEF = ROOT / "research/bronze-altar/hypothesis-a.json"
A = load(RECIPE)
SOURCE_BRIEF = load(BRIEF)


class AltarCSourceAuditTests(unittest.TestCase):
    def test_original_a_and_exact_evidence_identity(self):
        result = audit_network_hypothesis_c(A, SOURCE_BRIEF)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["audited_hypothesis_id"], "altar-hypothesis-a")
        self.assertEqual(result["original_recipe_sha256"],
                         "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf")
        self.assertEqual(result["original_feature_brief_sha256"],
                         "4388878ba1c629c93ab5cb5bcacd907664fabf5869579935d022e354b6fbd778")
        self.assertEqual(result["observed_a"]["part_count"], 15)

    def test_horizontal_actual_compiled_grid_bounds(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertEqual(a["grating_orientation"], "HORIZONTAL_SOURCE_MESH")
        self.assertEqual(a["grating_dimensions_m"], [2.172, 2.172, 0.032])
        self.assertEqual(a["grating_mesh_z_extent_m"], [0.6778, 0.7098])
        self.assertEqual(a["grating_nominal_z_m"], 0.6858)

    def test_body_halfway_is_a_nominal_z_not_complete_network_extent(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertEqual(a["body_height_m"], 1.3716)
        self.assertEqual(a["grating_nominal_z_m"], a["body_height_m"] / 2)
        self.assertNotEqual(a["grating_nominal_z_m"], a["grating_mesh_z_extent_m"][1])

    def test_four_ring_coordinates_are_not_grid_corners(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertEqual(a["ring_count"], 4)
        centers = {tuple(row["center_m"]) for row in a["rings"]}
        self.assertEqual(centers, {
            (-1.1955, -0.6858, 0.6858),(-1.1955, 0.6858, 0.6858),
            (1.1955, -0.6858, 0.6858),(1.1955, 0.6858, 0.6858)
        })
        self.assertTrue(all(row["ring_center_y_offset_from_grid_corner_m"] == 0.4002
                            for row in a["rings"]))

    def test_ring_meshes_are_x_disjoint_from_flat_grate(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertTrue(all(row["ring_grid_aabb_x_gap_m"] == 0.0225
                            for row in a["rings"]))
        self.assertTrue(all(row["grating_contact"] == "NO_AABB_X_OVERLAP"
                            for row in a["rings"]))
        self.assertEqual(a["ring_to_grating_attachment"], "NOT_MODELED_X_BOUNDS_DISJOINT")

    def test_ring_xy_offsets_from_nearest_grid_corner_are_measured(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertTrue(all(row["ring_center_to_nearest_grid_corner_xy_m"] == 0.41490998
                            for row in a["rings"]))

    def test_ring_to_pole_centerlines_have_nominal_clearance_only(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertTrue(all(row["pole_centerline_offset_xz_m"] == 0 for row in a["rings"]))
        self.assertTrue(all(row["nominal_ring_pole_radial_clearance_m"] == 0.028
                            for row in a["rings"]))
        self.assertTrue(all(row["structural_attachment"] == "NOT_ESTABLISHED"
                            for row in a["rings"]))
        self.assertEqual(a["ring_pole_mechanical_load_capacity"], "NOT_ESTABLISHED")

    def test_two_poles_span_the_ring_y_positions(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertEqual(len(a["carrying_poles"]), 2)
        for row in a["carrying_poles"]:
            self.assertEqual(row["y_extent_m"], [-1.793, 1.793])
            self.assertEqual(row["diameter_m"], 0.07)

    def test_separate_ledge_is_absent(self):
        a = audit_network_hypothesis_c(A, SOURCE_BRIEF)["observed_a"]
        self.assertFalse(a["separate_ledge_part"])
        self.assertEqual(a["grating_part_id"], "altar.grating")

    def test_c_is_not_created_or_positioned_by_diagnostic(self):
        c = audit_network_hypothesis_c(A, SOURCE_BRIEF)["hypothesis_c"]
        self.assertEqual(c["id"], "altar-hypothesis-c")
        self.assertEqual(c["status"], "PROPOSED_NOT_MODELED")
        for key in ("recipe", "feature_brief", "native_blender_model"):
            self.assertEqual(c[key], "NOT_CREATED")
        self.assertEqual(c["network_vertical_extent"], "UNDETERMINED")
        self.assertEqual(c["separate_ledge_dimensions"], "UNDETERMINED")
        self.assertEqual(c["corner_ring_supports"], "NOT_GENERATED")

    def test_rights_editorial_visual_consumer_gates_are_not_silently_approved(self):
        r = audit_network_hypothesis_c(A, SOURCE_BRIEF)
        for key in ("source_editorial", "visual", "rights", "consumer"):
            self.assertEqual(r["review"][key], "NOT_ESTABLISHED")
        self.assertEqual(r["review"]["geometry_technical"], "SOURCE_ONLY_NOT_NATIVE")
        self.assertEqual(r["review"]["publication"], "NOT_AUTHORIZED")
        self.assertTrue(r["reader"]["observed_source_not_live_binding"])
        self.assertFalse(r["reader"]["scripture_quotes_included"])

    def test_research_decisions_remain_explicitly_unresolved(self):
        r = audit_network_hypothesis_c(A, SOURCE_BRIEF)
        self.assertEqual(len(r["research_decisions"]), 5)
        self.assertTrue(all("UNDECIDED" in v or "UNVERIFIED" in v
                            for v in r["research_decisions"]))

    def test_original_sources_and_objects_are_not_mutated(self):
        original_recipe = RECIPE.read_bytes()
        original_brief = BRIEF.read_bytes()
        copied_recipe = deepcopy(A)
        copied_brief = deepcopy(SOURCE_BRIEF)
        r = inspect_network_hypothesis_c(RECIPE, BRIEF)
        self.assertFalse(r["writes_performed"])
        self.assertEqual(r["blender_execution"], "NOT_RUN")
        self.assertEqual(r["edge_execution"], "NOT_RUN")
        self.assertEqual(original_recipe, RECIPE.read_bytes())
        self.assertEqual(original_brief, BRIEF.read_bytes())
        self.assertEqual(copied_recipe, A)
        self.assertEqual(copied_brief, SOURCE_BRIEF)

    def test_changed_baseline_recipe_rejected(self):
        changed = deepcopy(A)
        changed["parameters"]["grate_fraction"] = 0.55
        with self.assertRaisesRegex(Error, "PINNED_A_ONLY"):
            audit_network_hypothesis_c(changed, SOURCE_BRIEF)

    def test_hypothesis_b_or_wrong_generator_rejected(self):
        changed = deepcopy(A)
        changed["generator"] = "altar.v2"
        with self.assertRaises(Error):
            audit_network_hypothesis_c(changed, SOURCE_BRIEF)

    def test_structurally_valid_changed_research_brief_rejected(self):
        changed = deepcopy(SOURCE_BRIEF)
        changed["features"][0]["summary"] += " New, unreviewed interpretation."
        with self.assertRaisesRegex(Error, "PINNED_A_BRIEF_ONLY"):
            audit_network_hypothesis_c(A, changed)

    def test_changed_reader_blob_rejected(self):
        changed = deepcopy(SOURCE_BRIEF)
        changed["source"]["verse_file_git_blob_sha1"] = "f" * 40
        with self.assertRaisesRegex(Error, "Unsupported exact Reader source"):
            audit_network_hypothesis_c(A, changed)

    def test_forged_review_or_publication_state_rejected(self):
        changed = deepcopy(SOURCE_BRIEF)
        changed["review"]["rights"] = "APPROVED"
        with self.assertRaisesRegex(Error, "cannot grant itself"):
            audit_network_hypothesis_c(A, changed)

    def test_missing_part_inventory_fails_closed(self):
        parts = compile_geometry(A)
        with patch("bible3d.altar_c_diagnostics.compile_geometry",
                   return_value=parts[:-1]):
            with self.assertRaisesRegex(Error, "part inventory"):
                audit_network_hypothesis_c(A, SOURCE_BRIEF)

    @staticmethod
    def _call_cli(*args):
        output = io.StringIO()
        with redirect_stdout(output):
            rc = main(["evidence", "network", *args])
        return rc, json.loads(output.getvalue())

    def test_cli_emits_one_json_receipt(self):
        rc, r = self._call_cli("--recipe", "bronze-altar", "--file", str(BRIEF))
        self.assertEqual(rc, 0)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["observed_a"]["ring_count"], 4)
        self.assertFalse(r["writes_performed"])

    def test_cli_requires_original_feature_brief(self):
        rc, r = self._call_cli("--recipe", "bronze-altar")
        self.assertEqual(rc, 2)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("requires --file", r["message"])

    def test_cli_refuses_saved_run_to_prevent_native_claim(self):
        rc, r = self._call_cli("--recipe", "bronze-altar",
                               "--file", str(BRIEF), "--run", "untrusted/run")
        self.assertEqual(rc, 2)
        self.assertEqual(r["status"], "FAIL")
        self.assertIn("refuses --run", r["message"])


if __name__ == "__main__":
    unittest.main()
