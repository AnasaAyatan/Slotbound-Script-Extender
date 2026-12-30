"""Manifest parser and planner tests; synthetic packages only."""
import json
from pathlib import Path
import tempfile
import unittest

from src.core.plugin_manifest import ManifestError, parse_manifest, read_manifest, read_mods, version, version_range
from src.core.resolve_mods import resolve


def fixture(mid="test.mod", **overrides):
    return {
        "schema_version": 1, "id": mid, "name": mid, "version": "1.0.0",
        "entrypoint": "main.lua", "requires_sbse": ">=0.1.0 <1.0.0", **overrides,
    }


class ManifestTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_manifest(fixture()).version, (1, 0, 0))

    def test_version_ranges(self):
        constraint = version_range(">=1.2.0 <2.0.0")
        self.assertTrue(constraint.accepts(version("1.2.0")))
        self.assertTrue(constraint.accepts(version("1.10.0")))
        self.assertFalse(constraint.accepts(version("2.0.0")))
        self.assertFalse(constraint.accepts(version("1.1.9")))
        self.assertTrue(version_range("*").accepts(version("99.0.1")))
        self.assertTrue(version_range("1.0.0").accepts(version("1.0.0")))
        self.assertFalse(version_range(">1.0.0 <=2.0.0").accepts(version("1.0.0")))

    def test_bad_version_syntax(self):
        for value in ("1.0", "01.0.0", "1.0.0-beta", "^1.0.0"):
            with self.subTest(value=value), self.assertRaises(ManifestError):
                version(value)

    def test_bad_range_syntax(self):
        for value in ("", "^1.0.0", ">= 1.0.0", "1.*", "1.0.0 || 2.0.0"):
            with self.subTest(value=value), self.assertRaises(ManifestError):
                version_range(value)

    def test_unknown_field(self):
        with self.assertRaises(ManifestError):
            parse_manifest(fixture(requieres={}))

    def test_schema_bool_rejected(self):
        with self.assertRaises(ManifestError):
            parse_manifest(fixture(schema_version=True))

    def test_invalid_ids(self):
        for mid in ("Test.Mod", "../test", "test..mod", "con", "a/b", "a"*97):
            with self.subTest(mid=mid), self.assertRaises(ManifestError):
                parse_manifest(fixture(mid))

    def test_unsafe_entrypoints(self):
        for path in ("../outside.lua", "/main.lua", "C:/main.lua", "dir\\main.lua",
                     "main.exe", "dir//main.lua", "dir/./main.lua", "nul.lua"):
            with self.subTest(path=path), self.assertRaises(ManifestError):
                parse_manifest(fixture(entrypoint=path))

    def test_self_relations(self):
        for changes in ({"requires": {"test.mod": "*"}}, {"conflicts": {"test.mod": "*"}},
                        {"load_after": ["test.mod"]}):
            with self.subTest(changes=changes), self.assertRaises(ManifestError):
                parse_manifest(fixture(**changes))

    def test_invalid_game_build(self):
        for builds in ([27477013], ["abc"], ["123", "123"]):
            with self.subTest(builds=builds), self.assertRaises(ManifestError):
                parse_manifest(fixture(game_builds=builds))


class SettingManifestTests(unittest.TestCase):
    def specs(self):
        return {
            "enabled": {"type": "toggle", "label": "Enabled", "default": True},
            "count": {"type": "slider", "label": "Count", "min": -2, "max": 8, "step": 2, "default": 0},
            "style": {"type": "choice", "label": "Style", "options": ["A", "B option"], "default": "A"},
        }

    def test_optional_settings_and_defaults(self):
        from src.core.plugin_manifest import effective_config
        self.assertEqual(parse_manifest(fixture()).settings, {})
        m = parse_manifest(fixture(settings=self.specs()))
        self.assertEqual(effective_config(m, {"legacy": {"a": 1}}),
                         {"enabled": True, "count": 0, "style": "A", "legacy": {"a": 1}})

    def test_settings_strict_type_and_field_rejection(self):
        for bad in ([], None, {"x": {"type": "lua", "label": "X", "default": "return 1"}},
                    {"../x": self.specs()["enabled"]}, {"x": {**self.specs()["enabled"], "run": "abc"}},
                    {str(n): self.specs()["enabled"] for n in range(25)}):
            with self.subTest(bad=bad), self.assertRaises(ManifestError):
                parse_manifest(fixture(settings=bad))

    def test_toggle_default_must_be_boolean(self):
        for value in (0, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(ManifestError):
                parse_manifest(fixture(settings={"enabled": {**self.specs()["enabled"], "default": value}}))

    def test_slider_grid_and_bounds(self):
        for change in ({"default": True}, {"default": 1}, {"default": 0.0}, {"step": 0},
                       {"step": 3}, {"max": 100001}, {"min": 10}, {"min": -100000, "max": 100000, "step": 1}):
            with self.subTest(change=change), self.assertRaises(ManifestError):
                parse_manifest(fixture(settings={"count": {**self.specs()["count"], **change}}))

    def test_choice_validation(self):
        for change in ({"default": "C"}, {"options": ["A", "A"]}, {"options": ["A", "B\n"]},
                       {"options": ["A", " B"]}, {"options": ["A", 2]}, {"options": ["A"]}):
            with self.subTest(change=change), self.assertRaises(ManifestError):
                parse_manifest(fixture(settings={"style": {**self.specs()["style"], **change}}))

    def test_bad_saved_override_fails_effective_config(self):
        from src.core.plugin_manifest import effective_config, setting_rows
        m = parse_manifest(fixture(settings=self.specs()))
        for key, value in (("enabled", 1), ("count", 9), ("style", "Other")):
            with self.subTest(key=key), self.assertRaisesRegex(ManifestError, key):
                effective_config(m, {key: value})
        rows = {r["key"]: r for r in setting_rows(m, {"count": 9})}
        self.assertEqual((rows["count"]["state"], rows["count"]["value"]), ("invalid", 0))

    def test_manifest_settings_copy_isolated(self):
        specs = self.specs()
        m = parse_manifest(fixture(settings=specs))
        specs["style"]["options"].append("C")
        self.assertNotIn("C", m.settings["style"]["options"])


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package = self.root / "test.mod"
        self.package.mkdir()
        self.path = self.package / "mod.json"
        self.path.write_text(json.dumps(fixture()), encoding="utf-8")
        (self.package / "main.lua").write_text("return {}", encoding="utf-8")

    def test_directory_scan(self):
        self.assertEqual(set(read_mods(self.root)), {"test.mod"})

    def test_json_duplicate_key(self):
        self.path.write_text('{"id":"a","id":"b"}')
        with self.assertRaisesRegex(ManifestError, "Duplicate JSON"):
            read_manifest(self.package)

    def test_directory_id_mismatch(self):
        self.path.write_text(json.dumps(fixture("other.mod")))
        with self.assertRaisesRegex(ManifestError, "Directory name"):
            read_manifest(self.package)

    def test_missing_entrypoint(self):
        (self.package / "main.lua").unlink()
        with self.assertRaisesRegex(ManifestError, "Missing"):
            read_manifest(self.package)

    def test_invalid_package_not_silently_skipped(self):
        (self.root / "invalid").mkdir()
        with self.assertRaises(ManifestError):
            read_mods(self.root)

    def test_oversized_manifest(self):
        self.path.write_text(" " * (128 * 1024 + 1))
        with self.assertRaisesRegex(ManifestError, "128 KiB"):
            read_manifest(self.package)


class ResolverTests(unittest.TestCase):
    def plan(self, manifests, requested, **kwargs):
        installed = {p.id: p for p in (parse_manifest(m) for m in manifests)}
        return resolve(installed, requested, kwargs.get("api_version", "0.1.0"), kwargs.get("game_build"))

    def assert_blocked(self, plan, part):
        self.assertEqual(plan["status"], "plan_blocked")
        self.assertEqual(plan["load_order"], [])
        self.assertFalse(plan["runtime_allowed"])
        self.assertTrue(any(part in e for e in plan["errors"]), plan)

    def test_transitive_dependencies(self):
        mods = [fixture("c", requires={"b": "*"}), fixture("b", requires={"a": ">=1.0.0"}), fixture("a")]
        plan = self.plan(mods, ["c"])
        self.assertEqual(plan["load_order"], ["a", "b", "c"])
        self.assertEqual(plan["auto_included"], ["a", "b"])
        self.assertEqual(plan["status"], "plan_valid")
        self.assertFalse(plan["runtime_allowed"])

    def test_missing_dependency(self):
        self.assert_blocked(self.plan([fixture("a", requires={"b": "*"})], ["a"]), "missing dependency")

    def test_missing_requested(self):
        self.assert_blocked(self.plan([], ["a"]), "Missing mod")

    def test_version_mismatch(self):
        self.assert_blocked(self.plan([fixture("a", requires={"b": ">=2.0.0"}), fixture("b")], ["a"]), "installed 1.0.0")

    def test_sbse_version_mismatch(self):
        self.assert_blocked(self.plan([fixture("a", requires_sbse=">=2.0.0")], ["a"]), "requires SBSE")

    def test_game_build_constraint(self):
        mods = [fixture("a", game_builds=["27477013"])]
        self.assert_blocked(self.plan(mods, ["a"]), "observed unknown")
        self.assert_blocked(self.plan(mods, ["a"], game_build="2"), "observed 2")
        self.assertEqual(self.plan(mods, ["a"], game_build="27477013")["load_order"], ["a"])

    def test_conflict_bidirectional_selection(self):
        mods = [fixture("a", conflicts={"b": "*"}), fixture("b")]
        self.assert_blocked(self.plan(mods, ["b", "a"]), "conflicts")
        self.assertEqual(self.plan(mods, ["b"])["load_order"], ["b"])

    def test_nonmatching_conflict_range(self):
        mods = [fixture("a", conflicts={"b": ">=2.0.0"}), fixture("b")]
        self.assertEqual(self.plan(mods, ["a", "b"])["load_order"], ["a", "b"])

    def test_dependency_cycle(self):
        mods = [fixture("a", requires={"b": "*"}), fixture("b", requires={"a": "*"})]
        self.assert_blocked(self.plan(mods, ["a"]), "cycle")

    def test_load_after_cycle(self):
        mods = [fixture("a", load_after=["b"]), fixture("b", load_after=["a"])]
        self.assert_blocked(self.plan(mods, ["a", "b"]), "cycle")

    def test_load_after_only_selected(self):
        mods = [fixture("a", load_after=["z"]), fixture("z")]
        self.assertEqual(self.plan(mods, ["a"])["load_order"], ["a"])
        self.assertEqual(self.plan(mods, ["a", "z"])["load_order"], ["z", "a"])

    def test_stable_order(self):
        mods = [fixture("c"), fixture("b"), fixture("a")]
        self.assertEqual(self.plan(mods, ["c", "a", "b"])["load_order"], ["a", "b", "c"])
        self.assertEqual(self.plan(list(reversed(mods)), ["a", "b", "c"])["load_order"], ["a", "b", "c"])

    def test_no_selection(self):
        result = self.plan([fixture("a")], [])
        self.assertEqual(result["load_order"], [])
        self.assertEqual(result["status"], "plan_valid")
        self.assertFalse(result["runtime_allowed"])


if __name__ == "__main__":
    unittest.main()
