import _isolation  # noqa: F401  (must precede kkvrm imports)
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _bundles import write_bundle

from kkvrm import bundle
from kkvrm.__main__ import format_table, main, parse_kkbp_option, summarize
from kkvrm.cache import source_digest
from kkvrm.expressions import choose_presets
from kkvrm.inspection import inspect_export
from kkvrm.locate import character_name, export_format, find_card, latest_export, list_exports, resolve_input
from kkvrm.options import validate_options
from kkvrm.shaders import classify_material


def run(argv):
    out, err = [], []
    with mock.patch("sys.stdout") as stdout, mock.patch("sys.stderr") as stderr:
        stdout.write.side_effect = out.append
        stderr.write.side_effect = err.append
        code = main(argv)
    return code, "".join(out), "".join(err)


class ManifestTests(unittest.TestCase):
    def test_info_reports_release_features(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp)
            info = bundle.info(folder)
            self.assertEqual(info["game"], "KKS")
            self.assertEqual(info["outfits"], [0, 1])
            self.assertEqual(info["exporter_version"], "2026.12.13")
            self.assertEqual(info["features"], {"body_without_clothes": True, "nsfw_meshes": True})
            self.assertEqual(Path(info["card"]).name, "card.png")
            self.assertEqual(info["warnings"], [])

    def test_older_bundle_lacks_new_features(self):
        with tempfile.TemporaryDirectory() as temp:
            info = bundle.info(write_bundle(temp, schema="1.4"))
            self.assertEqual(info["features"], {"body_without_clothes": False, "nsfw_meshes": False})

    def test_newer_minor_warns_and_other_major_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIn("newer", bundle.info(write_bundle(temp, name="a", schema="1.9"))["warnings"][0])
            with self.assertRaisesRegex(bundle.BundleError, "not supported"):
                bundle.info(write_bundle(temp, name="b", schema="2.0"))

    def test_malformed_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp)
            for broken in ('{"game": "KKS", "schema_version": 1}', '[]', '{"game": "HS2", "schema_version": "1.6"}',
                           '{"game": "KKS", "schema_version": "1.6", "passes": []}', "{not json"):
                (folder / "manifest.json").write_text(broken, encoding="utf-8")
                with self.assertRaises(bundle.BundleError, msg=broken):
                    bundle.read_manifest(folder)
            self.assertIsNone(bundle.character_name(folder))


class LocateBundleTests(unittest.TestCase):
    def test_bundle_is_an_export_named_by_its_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp, character="Mika Kurosawa")
            self.assertEqual(export_format(folder), "bundle")
            self.assertEqual(character_name(folder), "Mika Kurosawa")
            self.assertEqual(find_card(folder), folder / "card.png")
            resolved, card, game = resolve_input(folder / "card.png")
            self.assertEqual((resolved, card.name, game), (folder.resolve(), "card.png", "sunshine"))

    def test_svs_bundle_keeps_its_card_and_game(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp, game="SVS")
            (folder / "card.png").write_bytes(b"PNG not a koikatsu card")
            self.assertEqual(find_card(folder), folder / "card.png")
            resolved, card, game = resolve_input(folder)
            self.assertEqual((resolved, card.name, game), (folder.resolve(), "card.png", None))
            code, out, _ = run(["list", str(folder)])
            self.assertEqual((code, json.loads(out)[0]["game"]), (0, "svs"))

    def test_unfinished_bundle_is_skipped_and_explained(self):
        with tempfile.TemporaryDirectory() as temp:
            done = write_bundle(temp, name="done")
            pending = write_bundle(temp, name="pending", manifest=False, card=False)
            self.assertEqual(list_exports(temp), [done])
            with self.assertRaisesRegex(FileNotFoundError, "unfinished"):
                resolve_input(pending)

    def test_latest_export_uses_manifest_time(self):
        with tempfile.TemporaryDirectory() as temp:
            old = write_bundle(temp, name="b_old")
            new = write_bundle(temp, name="a_new")
            os.utime(old / "manifest.json", (1_000_000, 1_000_000))
            os.utime(new / "manifest.json", (2_000_000, 2_000_000))
            self.assertEqual(latest_export(temp), new)
            self.assertEqual(latest_export(old), Path(old))
            with self.assertRaises(FileNotFoundError):
                latest_export(Path(temp) / "a_new" / "outfits")


class SkeletonAndPhysicsTests(unittest.TestCase):
    def test_humanoid_from_bone_roles(self):
        with tempfile.TemporaryDirectory() as temp:
            mapped, missing = bundle.humanoid(bundle.skeleton(write_bundle(temp)))
        self.assertEqual(missing, [])
        self.assertEqual(mapped["hips"], "cf_j_hips")
        self.assertEqual(mapped["left_thumb_metacarpal"], "cf_j_thumb01_L")
        self.assertNotIn("left_breast", mapped)

    def test_chain_categories_follow_groups_and_ancestors(self):
        with tempfile.TemporaryDirectory() as temp:
            sources = bundle.physics_sources(write_bundle(temp))
        categories = {item["root"]: (item["category"], item["coordinate"]) for item in sources["dynamics"]}
        self.assertEqual(categories, {"cf_J_hairB_00": ("hair", 0), "cf_j_sk_00_00": ("skirt", 0),
                                      "ribbon_00": ("cloth", 0), "acc_chain_00": ("accessory", 1)})
        self.assertEqual(sources["colliders"][0]["name"], "head_col")

    def test_disabled_and_broken_chains(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp, chains=[{"root": 3}, {"root": "cf_J_hairB_00", "weight": 0, "particles": []}])
            sources = bundle.physics_sources(folder)
            (folder / "physics.json").write_text("{bad", encoding="utf-8")
            broken = bundle.physics_sources(folder)
        self.assertEqual(len(sources["dynamics"]), 1)
        self.assertFalse(sources["dynamics"][0]["enabled"])
        self.assertEqual(sources["dynamics"][0]["bones"], ["cf_J_hairB_00"])
        self.assertTrue(any("no root" in item for item in sources["warnings"]))
        self.assertEqual(broken["dynamics"], [])
        self.assertTrue(broken["warnings"])

    def test_materials_carry_blend_modes_and_roles(self):
        with tempfile.TemporaryDirectory() as temp:
            materials = bundle.materials(write_bundle(temp))
        self.assertEqual(materials["c_m_top"]["alpha_mode"], "MASK")
        self.assertEqual(materials["c_m_hitomi"]["alpha_mode"], "BLEND")
        self.assertEqual(classify_material("x", materials["cf_m_skin_body"]["role"], known=True), "skin")
        self.assertEqual(classify_material("x", "eye_l", known=True), "eye")
        self.assertIsNone(classify_material("cf_m_hair_front", None, known=True))
        self.assertEqual(classify_material("cf_m_hair_front"), "hair")
        self.assertEqual(classify_material("cf_m_body"), "skin")
        self.assertEqual(classify_material("c_m_hitomi"), "eye")

    def test_world_rest_and_collider_segment(self):
        records = [{"name": "root", "parent": None, "translation": [0, 1, 0], "rotation": [0, 0, 0.7071068, 0.7071068]},
                   {"name": "child", "parent": "root", "translation": [1, 0, 0], "rotation": [0, 0, 0, 1]}]
        rest = bundle.world_rest(records)
        position, _rotation = rest["child"]
        # A 90 degree turn about Z takes the child's +X offset to +Y.
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(position, (0, 2, 0))))
        start, end, radius = bundle.collider_segment({"bone": "root", "center": [0, 0, 0], "rotation": [0, 0, 0, 1],
                                                      "radius": 0.1, "height": 0.6, "direction": "x"}, rest)
        self.assertEqual(radius, 0.1)
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(start, (0, 0.8, 0))))
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(end, (0, 1.2, 0))))
        self.assertEqual(bundle.gltf_to_blender((1, 2, 3)), (1, -3, 2))
        for bad in ({"bound": "inside", "bone": "root"}, {"bone": "nope"},
                    {"bone": "root", "radius": 0, "direction": "x"}, {"bone": "root", "radius": 1, "direction": "w"}):
            with self.assertRaises(ValueError):
                bundle.collider_segment(bad, rest)

    def test_inspect_bundle_plans_physics_without_blender(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp)
            report = inspect_export(folder, physics=True, options=validate_options({"physics": {"preset": "balanced"}}))
            limited = inspect_export(folder, physics=True, options=validate_options({"outfit": 7}))
        self.assertEqual(report["format"], "bundle")
        self.assertEqual(report["humanoid"]["missing_required"], [])
        self.assertEqual(report["blend_modes"], {"alpha": 1, "cutout": 1, "opaque": 1})
        counts = report["physics"]["counts"]
        self.assertGreaterEqual(counts["hair"], 1)
        self.assertGreaterEqual(counts["cloth"], 1)
        self.assertGreaterEqual(counts["bust"], 1)
        self.assertIn("outfit 7", limited["warnings"][0])


class OptionAndCacheTests(unittest.TestCase):
    def test_kkbp_option_parsing(self):
        self.assertEqual(parse_kkbp_option("separate_clothing=true"), ("separate_clothing", True))
        self.assertEqual(parse_kkbp_option(" use_sun = off "), ("use_sun", False))
        self.assertEqual(parse_kkbp_option("export_atlas_size=4096"), ("export_atlas_size", 4096))
        self.assertEqual(parse_kkbp_option("tint=0.5"), ("tint", 0.5))
        self.assertEqual(parse_kkbp_option("shader=cycles"), ("shader", "cycles"))
        self.assertEqual(parse_kkbp_option("x=nan"), ("x", "nan"))
        with self.assertRaises(ValueError):
            parse_kkbp_option("no_equals")

    def test_cache_ignores_files_kkbp_writes_into_the_bundle(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = write_bundle(temp)
            before = source_digest(folder)
            for name in ("kkbp_cache/meshes/a.json", "kkbp_blender_export/fbx_textures/a.png"):
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(b"x")
            self.assertEqual(source_digest(folder), before)
            (folder / "body.glb").write_bytes(b"glTF changed")
            self.assertNotEqual(source_digest(folder), before)

    def test_expression_names_from_the_2026_contract(self):
        chosen = choose_presets(["Mouth A", "Mouth Big A", "Mouth Big A, Closed", "Eye Closed", "Eye Winking L",
                                 "Eye Winking R", "Body Without Clothes", "Gag Heart Eyes"])
        self.assertEqual(chosen, {"Mouth A": "aa", "Eye Closed": "blink", "Eye Winking L": "blink_left",
                                  "Eye Winking R": "blink_right"})


class CliBundleTests(unittest.TestCase):
    def test_list_table_and_json(self):
        with tempfile.TemporaryDirectory() as temp:
            write_bundle(temp, name="b", character="Mika")
            write_bundle(temp, name="a", character="Ada", schema="1.4", outfits=(0,))
            code, out, _ = run(["list", temp])
            report = json.loads(out)
            self.assertEqual(code, 0)
            self.assertEqual([item["name"] for item in report], ["Ada", "Mika"])
            self.assertEqual(report[1]["format"], "bundle")
            self.assertEqual(report[1]["kkbp_game"], "KKS")
            self.assertEqual(report[1]["features"]["nsfw_meshes"], True)
            code, out, _ = run(["list", temp, "--table"])
            self.assertEqual(code, 0)
            self.assertIn("bundle 1.6", out)
            self.assertIn("0,1", out)
            self.assertTrue(out.splitlines()[0].startswith("NAME"))

    def test_list_defaults_to_configured_export_root(self):
        with tempfile.TemporaryDirectory() as temp:
            write_bundle(temp)
            with mock.patch("kkvrm.__main__.load", return_value={"export_root": temp}):
                code, out, _ = run(["list", "--table"])
            self.assertEqual(code, 0)
            self.assertIn("Mika", out)
            with mock.patch("kkvrm.__main__.load", return_value={}):
                code, _out, err = run(["list"])
            self.assertEqual(code, 1)
            self.assertIn("export root", err)

    def test_convert_latest_dry_run(self):
        with tempfile.TemporaryDirectory() as temp:
            old = write_bundle(temp, name="old", character="Old")
            new = write_bundle(temp, name="new", character="New")
            os.utime(old / "manifest.json", (1_000_000, 1_000_000))
            os.utime(new / "manifest.json", (2_000_000, 2_000_000))
            output = Path(temp) / "out"
            code, out, err = run(["convert", temp, "--latest", "--dry-run", "-o", str(output / "x.vrm"),
                                  "--nsfw-meshes", "--body-without-clothes", "apply", "--kkbp-option", "separate_clothing=true"])
            self.assertEqual(code, 0, err)
            self.assertIn("latest export", err)
            plan = json.loads(err[err.index("{"):])
            self.assertEqual(Path(plan["payload"]["import_dir"]), new.resolve())
            self.assertEqual(plan["payload"]["name"], "New")
            options = plan["payload"]["options"]
            self.assertEqual((options["nsfw_meshes"], options["body_without_clothes"]), (True, "apply"))
            self.assertEqual(options["kkbp_options"], {"separate_clothing": True})
            self.assertFalse(output.exists())
            code, _out, err = run(["convert", "--dry-run"])
            self.assertEqual(code, 1)
            self.assertIn("--latest", err)
            code, _out, err = run(["convert", temp, "--dry-run", "--kkbp-option", "armature=rigify"])
            self.assertEqual(code, 1)
            self.assertIn("set by KKVRM", err)

    def test_watch_once_converts_each_new_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "exports"
            write_bundle(root, name="one", character="One")
            calls = []

            def fake_convert(folder, output, **kwargs):
                calls.append((Path(folder).name, Path(output).name))
                return {"ok": True, "output": str(output), "elapsed_seconds": 1}

            with mock.patch("kkvrm.__main__.convert", side_effect=fake_convert):
                code, _out, _err = run(["watch", str(root), "--once", "-o", str(Path(temp) / "vrm"), "--quiet"])
                self.assertEqual((code, calls), (0, []))
                code, _out, _err = run(["watch", str(root), "--once", "--existing", "-o", str(Path(temp) / "vrm"), "--quiet"])
            self.assertEqual(code, 0)
            self.assertEqual(calls, [("one", "One.vrm")])
            with self.assertRaises(SystemExit):
                with mock.patch("sys.stderr"):
                    main(["watch", str(root), "--interval", "x"])
            code, _out, err = run(["watch", str(root), "--once", "--interval", "0"])
            self.assertEqual(code, 1)
            self.assertIn("interval", err)

    def test_summary_line(self):
        text = summarize({"output": "C:/out/Mika.vrm", "height": 1.55, "bones": 52, "springs": 7, "colliders": 3,
                          "materials": 12, "expressions": {"preset_binds": 11, "custom": 140}, "elapsed_seconds": 75,
                          "warnings": [f"w{index}" for index in range(7)]})
        self.assertIn("Mika.vrm: 1.55 m, 52 humanoid bones, 7 springs", text)
        self.assertIn("11 preset + 140 custom expressions", text)
        self.assertIn("in 1m 15s", text)
        self.assertIn("2 more warnings in Mika.report.json", text)
        self.assertEqual(format_table([]).splitlines()[0].split()[0], "NAME")


if __name__ == "__main__":
    unittest.main()
