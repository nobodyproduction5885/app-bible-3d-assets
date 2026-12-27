"""Tightly bounded legacy A source compatibility; no native Blender is run."""
from __future__ import annotations

import copy
from pathlib import Path
import unittest
from bible3d.contracts import validate_recipe
from bible3d.io import Error, digest, file_hash, load
from bible3d.verification import _inspection_geometry_compatibility

ROOT = Path(__file__).resolve().parents[1]
A = load(ROOT / "recipes/bronze-altar.json")
OLD = "b6515d7e0844ae480f13ff19888cd07e0329527ae4ce9ddecc1befa58e3a4699"
RECIPE = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"


def candidate_b():
    r = copy.deepcopy(A)
    r["generator"] = "altar.v2"
    r["interpretation"]["id"] = "altar-hypothesis-b"
    r["parameters"]["total_height_cubits"] = r["parameters"].pop("body_height_cubits")
    return validate_recipe(r)


class LegacyReadOnlyContract(unittest.TestCase):
    def test_pin_is_a_different_source_version(self):
        self.assertNotEqual(OLD, file_hash(ROOT / "bible3d/geometry.py"))
        self.assertEqual(digest(A), RECIPE)

    def test_old_exact_a_is_supported_only_for_inspection(self):
        self.assertEqual(_inspection_geometry_compatibility(A, OLD),
                         "REVIEWED_LEGACY_ALTAR_A_READ_ONLY")

    def test_current_a_is_supported(self):
        self.assertEqual(_inspection_geometry_compatibility(A, file_hash(ROOT / "bible3d/geometry.py")),
                         "CURRENT_SOURCE")

    def test_current_b_is_supported(self):
        self.assertEqual(_inspection_geometry_compatibility(candidate_b(), file_hash(ROOT / "bible3d/geometry.py")),
                         "CURRENT_SOURCE")

    def test_legacy_b_must_be_refused(self):
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(candidate_b(), OLD)

    def test_unknown_historical_source_must_be_refused(self):
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(A, "a" * 64)

    def test_wrong_asset_cannot_use_old_source(self):
        changed = copy.deepcopy(A)
        changed["asset_id"] = "foreign-object"
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(changed, OLD)

    def test_wrong_hypothesis_cannot_use_old_source(self):
        changed = copy.deepcopy(A)
        changed["interpretation"]["id"] = "altar-hypothesis-b"
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(changed, OLD)

    def test_modified_a_recipe_is_not_auto_enrolled(self):
        changed = copy.deepcopy(A)
        changed["parameters"]["grate_spacing_m"] = 0.18
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(changed, OLD)

    def test_different_v1_cubit_is_not_auto_enrolled(self):
        changed = copy.deepcopy(A)
        changed["parameters"]["cubit_m"] = 0.46
        with self.assertRaisesRegex(Error, "Unsupported saved generator"):
            _inspection_geometry_compatibility(changed, OLD)

    def test_malformed_digest_cannot_pass(self):
        for value in ("", "a" * 63, "A" * 64, "b" * 65, None, True):
            with self.subTest(value=str(value)), self.assertRaises(Error):
                _inspection_geometry_compatibility(A, value)

    def test_recipe_and_model_inputs_remain_unchanged(self):
        original = copy.deepcopy(A)
        _inspection_geometry_compatibility(A, OLD)
        self.assertEqual(A, original)
        self.assertEqual(validate_recipe(A), A)
        self.assertEqual(digest(A), RECIPE)


if __name__ == "__main__":
    unittest.main()
