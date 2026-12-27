"""Synthetic source-only checks for the UNREVIEWED overall-height altar.v2 proposal.

No real Hypothesis B recipe/brief, Blender build, historical decision or model
is created or accepted by these tests.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from bible3d.build import plan
from bible3d.contracts import GENERATORS, validate_recipe
from bible3d.geometry import compile_geometry
from bible3d.io import Error, digest, load

ROOT = Path(__file__).resolve().parents[1]
A = load(ROOT / "recipes/bronze-altar.json")


def hypothetical_b():
    value = copy.deepcopy(A)
    value["title"] = "Bronze Altar — hypothesis B (unreviewed source-only test)"
    value["generator"] = "altar.v2"
    value["interpretation"]["id"] = "altar-hypothesis-b"
    value["interpretation"]["status"] = "unreviewed_reconstruction"
    value["interpretation"]["notes"] = [
        "TEST-ONLY candidate: three illustrative cubits includes horn tips.",
        "No editorial, visual, historical, rights, consumer or publication clearance.",
    ]
    value["parameters"]["total_height_cubits"] = value["parameters"].pop("body_height_cubits")
    return value


def z_bounds(parts, prefix):
    selected = [p.metadata()["bounds_m"] for p in parts if p.id.startswith(prefix)]
    return min(x["min"][2] for x in selected), max(x["max"][2] for x in selected)


class AltarV2HypothesisBSourceTests(unittest.TestCase):
    def test_a_exact_recipe_and_source_geometry_remain_identical(self):
        self.assertEqual(digest(A), "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf")
        parts = compile_geometry(A)
        self.assertEqual(len(parts), 15)
        self.assertEqual(z_bounds(parts, "altar.body."), (0.0, 1.3716))
        self.assertAlmostEqual(z_bounds(parts, "altar.horn.")[1], 1.5616, places=7)
        self.assertEqual(validate_recipe(A), A)

    def test_b_uses_separate_exact_parameter_and_hypothesis_id(self):
        b = hypothetical_b()
        self.assertEqual(validate_recipe(b), b)
        self.assertEqual(b["generator"], "altar.v2")
        self.assertEqual(b["interpretation"]["id"], "altar-hypothesis-b")
        self.assertEqual(b["interpretation"]["status"], "unreviewed_reconstruction")
        self.assertNotIn("body_height_cubits", b["parameters"])
        self.assertEqual(b["parameters"]["total_height_cubits"], 3.0)
        self.assertNotEqual(digest(A), digest(b))

    def test_b_total_is_three_cubits_including_horn_tips(self):
        parts = compile_geometry(hypothetical_b())
        self.assertEqual(len(parts), 15)
        self.assertEqual(z_bounds(parts, "altar.body."), (0.0, 1.1816))
        self.assertAlmostEqual(z_bounds(parts, "altar.horn.")[1], 1.3716, places=7)
        a_ids = {p.id for p in compile_geometry(A)}
        self.assertEqual({p.id for p in parts}, a_ids)

    def test_b_moving_body_moves_grate_rings_and_poles(self):
        old = {p.id: p.metadata() for p in compile_geometry(A)}
        new = {p.id: p.metadata() for p in compile_geometry(hypothetical_b())}
        self.assertEqual(set(old), set(new))
        self.assertTrue(all(old[k]["geometry_sha256"] != new[k]["geometry_sha256"] for k in old))
        self.assertEqual(z_bounds(compile_geometry(hypothetical_b()), "altar.grating")[0], 0.5828)

    def test_b_pointer_lineage_includes_horn_height_on_every_affected_part(self):
        for part in compile_geometry(hypothetical_b()):
            self.assertIn("/parameters/total_height_cubits", part.pointers)
            self.assertIn("/parameters/horn_height_m", part.pointers)
            self.assertNotIn("/parameters/body_height_cubits", part.pointers)
            self.assertEqual(len(part.pointers), len(set(part.pointers)))

    def test_v1_rejects_total_height_parameter_and_v2_rejects_body_parameter(self):
        old = copy.deepcopy(A)
        old["parameters"]["total_height_cubits"] = 3.0
        with self.assertRaises(Error):
            validate_recipe(old)
        new = hypothetical_b()
        new["parameters"]["body_height_cubits"] = 3.0
        with self.assertRaises(Error):
            validate_recipe(new)

    def test_v2_rejects_wrong_hypothesis_asset_and_approval(self):
        for field, value in (("id", "altar-hypothesis-a"), ("status", "synthetic")):
            b = hypothetical_b()
            b["interpretation"][field] = value
            with self.assertRaises(Error):
                validate_recipe(b)
        b = hypothetical_b()
        b["asset_id"] = "unrelated-object"
        with self.assertRaises(Error):
            validate_recipe(b)

    def test_v2_rejects_unapproved_dimensions_and_unknown_fields(self):
        for key, value in (("total_height_cubits", 2.9), ("total_height_cubits", 3.1),
                           ("horn_height_m", 0.41), ("cubit_m", float("nan"))):
            b = hypothetical_b()
            b["parameters"][key] = value
            with self.subTest(key=key, value=str(value)), self.assertRaises(Error):
                validate_recipe(b)
        b = hypothetical_b()
        b["parameters"]["script"] = "print('unsafe')"
        with self.assertRaises(Error):
            validate_recipe(b)

    def test_raising_b_horn_shortens_its_body_not_total_height(self):
        base = hypothetical_b()
        higher = hypothetical_b()
        higher["parameters"]["horn_height_m"] = 0.21
        before = compile_geometry(base)
        after = compile_geometry(higher)
        self.assertAlmostEqual(z_bounds(before, "altar.horn.")[1],
                               z_bounds(after, "altar.horn.")[1], places=7)
        self.assertEqual(z_bounds(after, "altar.body."), (0.0, 1.1616))
        self.assertNotEqual(z_bounds(before, "altar.grating"), z_bounds(after, "altar.grating"))

    def test_schema_companion_declares_v2_without_changing_v1(self):
        schema = load(ROOT / "schemas/recipe.schema.json")
        branches = {row["properties"]["generator"]["const"]: row for row in schema["oneOf"]}
        self.assertEqual(set(branches), {"vessel.v1", "altar.v1", "altar.v2"})
        params = branches["altar.v2"]["properties"]["parameters"]
        self.assertEqual(set(params["required"]), set(GENERATORS["altar.v2"]))
        self.assertEqual(set(params["properties"]), set(GENERATORS["altar.v2"]))
        self.assertEqual(branches["altar.v2"]["properties"]["interpretation"]["properties"]["id"]["const"],
                         "altar-hypothesis-b")
        self.assertEqual(branches["altar.v1"]["properties"]["parameters"]["properties"]
                         ["body_height_cubits"]["minimum"], 3.0)

    def test_b_plan_is_source_only_and_keeps_unreviewed_label(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic-b-input.json"
            path.write_text(json.dumps(hypothetical_b()), encoding="utf-8")
            report = plan(path, render=False)
            self.assertEqual(report["part_count"], 15)
            self.assertEqual(report["generator"], "altar.v2")
            self.assertEqual(report["editorial_status"], "unreviewed_reconstruction")
            self.assertFalse(report["writes_performed"])
        self.assertEqual(digest(A), "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf")


if __name__ == "__main__":
    unittest.main()
