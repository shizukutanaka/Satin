"""Regression tests for type boundaries in persisted from_dict payloads."""
import math
import os
import sys
import unittest

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
_CONFIG = os.path.join(_MAIN, "config")
sys.path.insert(0, _MAIN)
sys.path.insert(0, _CONFIG)

from plugins import PluginConfig, PluginMetadata  # noqa: E402
from user_profile import UserProfile  # noqa: E402
from utils_config import ConfigSchema  # noqa: E402


class PluginMetadataTypeGuardTests(unittest.TestCase):
    def test_valid_versions_and_optional_roundtrip(self):
        metadata = PluginMetadata.from_dict({
            "name": "p",
            "version": "1.2.3",
            "dependencies": [{"name": "d", "version": "2.0.0", "optional": True}],
        })
        self.assertEqual(metadata.version, "1.2.3")
        self.assertEqual(metadata.dependencies[0].version, "2.0.0")
        self.assertIs(metadata.dependencies[0].optional, True)

    def test_non_string_metadata_version_raises_named_error(self):
        for bad in (None, True, 10203, 1.2, float("nan"), ["1.2"]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"version.*str"):
                    PluginMetadata.from_dict({"name": "p", "version": bad})

    def test_non_string_dependency_version_raises_named_error(self):
        with self.assertRaisesRegex(ValueError, r"dependencies\[0\]\.version.*str"):
            PluginMetadata.from_dict({
                "name": "p",
                "version": "1.0.0",
                "dependencies": [{"name": "d", "version": 2.0, "optional": False}],
            })

    def test_non_bool_dependency_optional_raises_named_error(self):
        for bad in ("false", None, 0, 1, float("nan")):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"dependencies\[0\]\.optional.*bool"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "dependencies": [{"name": "d", "version": "1.0.0", "optional": bad}],
                    })

    def test_tuple_dependency_optional_is_validated(self):
        with self.assertRaisesRegex(ValueError, r"dependencies\[0\]\.optional.*bool"):
            PluginMetadata.from_dict({
                "name": "p",
                "version": "1.0.0",
                "dependencies": [("d", "1.0.0", "false")],
            })


class PluginConfigTypeGuardTests(unittest.TestCase):
    def test_valid_enabled_roundtrips(self):
        self.assertIs(PluginConfig.from_dict({"enabled": True}).enabled, True)
        self.assertIs(PluginConfig.from_dict({"enabled": False}).enabled, False)

    def test_non_bool_enabled_fails_closed_to_false_and_preserves_settings(self):
        for bad in ("false", "junk", None, 0, 1, float("nan"), float("inf")):
            with self.subTest(bad=bad):
                cfg = PluginConfig.from_dict({
                    "enabled": bad,
                    "settings": {"keep": "me"},
                })
                self.assertIs(cfg.enabled, False)
                self.assertEqual(cfg.settings, {"keep": "me"})


class ConfigSchemaTypeGuardTests(unittest.TestCase):
    def test_valid_version_roundtrips(self):
        schema = ConfigSchema.from_dict({
            "version": "1.2.3",
            "settings": {},
            "plugins": [],
        })
        self.assertEqual(schema.version, "1.2.3")

    def test_missing_version_still_uses_default(self):
        schema = ConfigSchema.from_dict({"settings": {}, "plugins": []})
        self.assertEqual(schema.version, "1.0.0")

    def test_non_string_version_raises_named_error(self):
        for bad in (None, True, 10203, 1.2, float("nan"), ["1.2"]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"version.*str"):
                    ConfigSchema.from_dict({
                        "version": bad,
                        "settings": {},
                        "plugins": [],
                    })


class UserProfileDateNumericGuardTests(unittest.TestCase):
    BASE = {
        "name": "Taro",
        "birthday": "06-15",
        "last_birthday_year": 2026,
        "interests": ["music"],
        "facts": {"favorite_food": "sushi"},
    }

    def test_valid_last_birthday_year_roundtrips(self):
        profile = UserProfile.from_dict(dict(self.BASE))
        self.assertEqual(profile._last_birthday_year, 2026)

    def test_malformed_last_birthday_year_falls_back_without_losing_profile(self):
        bad_values = (
            "2026",
            "junk",
            None,
            True,
            False,
            2026.0,
            2026.5,
            -1,
            10000,
            10 ** 100,
            float("nan"),
            float("inf"),
        )
        for bad in bad_values:
            with self.subTest(bad=bad):
                data = dict(self.BASE, last_birthday_year=bad)
                profile = UserProfile.from_dict(data)
                self.assertEqual(profile._last_birthday_year, 0)
                self.assertEqual(profile.name, "Taro")
                self.assertEqual(profile.birthday, "06-15")
                self.assertEqual(profile.interests, ["music"])
                self.assertEqual(profile.facts, {"favorite_food": "sushi"})

    def test_birthday_bad_types_already_degrade_to_empty_string(self):
        for bad in ("not-a-date", "13-99", None, True, 615, 10 ** 100, 6.15, math.nan):
            with self.subTest(bad=bad):
                profile = UserProfile.from_dict(dict(self.BASE, birthday=bad))
                self.assertEqual(profile.birthday, "")
                self.assertEqual(profile._last_birthday_year, 2026)


if __name__ == "__main__":
    unittest.main()
