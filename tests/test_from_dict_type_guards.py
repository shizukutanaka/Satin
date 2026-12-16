"""Regression tests for type boundaries in persisted from_dict payloads."""
import math
import os
import sys
import unittest

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
_CONFIG = os.path.join(_MAIN, "config")
sys.path.insert(0, _MAIN)
sys.path.insert(0, _CONFIG)

from persona import Persona  # noqa: E402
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

    def test_non_dict_input_raises_named_error(self):
        for bad in (None, "metadata", [("name", "p"), ("version", "1.0.0")], 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"data.*dict"):
                    PluginMetadata.from_dict(bad)  # type: ignore[arg-type]

    def test_non_string_name_raises_named_error(self):
        for bad in (None, True, 1, 1.2, ["p"]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"name.*str"):
                    PluginMetadata.from_dict({"name": bad, "version": "1.0.0"})

    def test_non_string_optional_text_fields_raise_named_errors(self):
        for field in ("description", "author", "url", "license"):
            for bad in (None, True, 1, 1.2, ["text"]):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaisesRegex(ValueError, rf"{field}.*str"):
                        PluginMetadata.from_dict({
                            "name": "p",
                            "version": "1.0.0",
                            field: bad,
                        })

    def test_valid_optional_text_fields_roundtrip(self):
        metadata = PluginMetadata.from_dict({
            "name": "p",
            "version": "1.0.0",
            "description": "desc",
            "author": "author",
            "url": "https://example.invalid",
            "license": "MIT",
        })
        self.assertEqual(metadata.description, "desc")
        self.assertEqual(metadata.author, "author")
        self.assertEqual(metadata.url, "https://example.invalid")
        self.assertEqual(metadata.license, "MIT")

    def test_malformed_dependencies_container_raises_named_error(self):
        for bad in (None, {}, "dep", 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"dependencies.*list"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "dependencies": bad,
                    })

    def test_malformed_dependency_entries_raise_indexed_error(self):
        for bad in (None, "dep", 1, [], ("d",)):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"dependencies\[0\].*dict.*list"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "dependencies": [bad],
                    })

    def test_non_string_dependency_names_raise_indexed_error(self):
        cases = (
            {"name": 1, "version": "1.0.0"},
            (1, "1.0.0"),
        )
        for dependency in cases:
            with self.subTest(dependency=dependency):
                with self.assertRaisesRegex(ValueError, r"dependencies\[0\]\.name.*str"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "dependencies": [dependency],
                    })

    def test_tuple_dependency_shorthand_still_roundtrips(self):
        metadata = PluginMetadata.from_dict({
            "name": "p",
            "version": "1.0.0",
            "dependencies": [("d", "1.0.0"), ["optional-d", "2.0.0", True]],
        })
        self.assertEqual([dep.name for dep in metadata.dependencies], ["d", "optional-d"])
        self.assertIs(metadata.dependencies[1].optional, True)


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

    def test_non_dict_input_raises_named_error(self):
        for bad in (None, "config", [("enabled", True)], 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"data.*dict"):
                    PluginConfig.from_dict(bad)  # type: ignore[arg-type]

    def test_non_dict_settings_raises_named_error(self):
        for bad in (None, "settings", [], 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"settings.*dict"):
                    PluginConfig.from_dict({"settings": bad})

    def test_valid_settings_and_error_roundtrip(self):
        cfg = PluginConfig.from_dict({
            "settings": {"keep": {"nested": True}},
            "error": "boom",
        })
        self.assertEqual(cfg.settings, {"keep": {"nested": True}})
        self.assertEqual(cfg.error, "boom")

    def test_non_string_error_raises_named_error(self):
        for bad in (True, False, 1, 1.2, Exception("boom"), ["boom"]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"error.*str"):
                    PluginConfig.from_dict({"error": bad})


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

    def test_non_dict_input_raises_named_error(self):
        for bad in (None, "config", [("version", "1.0.0")], 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"data.*dict"):
                    ConfigSchema.from_dict(bad)  # type: ignore[arg-type]

    def test_non_dict_settings_raises_named_error(self):
        for bad in (None, "settings", [], 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"settings.*dict"):
                    ConfigSchema.from_dict({"settings": bad, "plugins": []})

    def test_non_list_plugins_raises_named_error(self):
        for bad in (None, "plugins", {}, 1):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"plugins.*list"):
                    ConfigSchema.from_dict({"settings": {}, "plugins": bad})

    def test_non_dict_plugin_entries_raise_indexed_error(self):
        for bad in (None, "plugin", 1, []):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"plugins\[0\].*dict"):
                    ConfigSchema.from_dict({"settings": {}, "plugins": [bad]})

    def test_valid_settings_and_plugins_roundtrip(self):
        schema = ConfigSchema.from_dict({
            "version": "1.2.3",
            "settings": {"log_level": "INFO"},
            "plugins": [{"name": "demo", "enabled": True, "settings": {"x": 1}}],
        })
        self.assertEqual(schema.settings, {"log_level": "INFO"})
        self.assertEqual(schema.plugins, [{"name": "demo", "enabled": True, "settings": {"x": 1}}])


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

    def test_non_string_name_and_note_fall_back_without_stringifying(self):
        for field in ("name", "note"):
            for bad in (True, 42, 4.2, ["name"], {"name": "x"}):
                with self.subTest(field=field, bad=bad):
                    profile = UserProfile.from_dict(dict(self.BASE, **{field: bad}))
                    self.assertEqual(getattr(profile, field), "")
                    if field == "name":
                        self.assertEqual(profile.birthday, "06-15")
                        self.assertEqual(profile.interests, ["music"])

    def test_non_string_interest_items_are_dropped_not_stringified(self):
        profile = UserProfile.from_dict(dict(
            self.BASE,
            interests=["music", 42, None, True, 4.2, "coding"],
        ))
        self.assertEqual(profile.interests, ["music", "coding"])

    def test_non_string_fact_keys_and_values_are_dropped_not_stringified(self):
        profile = UserProfile.from_dict(dict(
            self.BASE,
            facts={
                "favorite_food": "sushi",
                "bad_value": 42,
                17: "bad_key",
                "none_value": None,
            },
        ))
        self.assertEqual(profile.facts, {"favorite_food": "sushi"})


class PersonaScalarGuardTests(unittest.TestCase):
    def test_valid_name_and_default_lang_roundtrip(self):
        persona = Persona.from_dict({
            "name": "Mimi",
            "default_lang": "en",
            "dialogue": {"en": {"talk": ["Hello"]}},
        })
        self.assertEqual(persona.name, "Mimi")
        self.assertEqual(persona.default_lang, "en")
        self.assertEqual(persona.lang, "en")
        self.assertEqual(persona.talk(), "Hello")

    def test_non_string_name_and_default_lang_fall_back_to_defaults(self):
        for bad in (True, 42, 4.2, ["en"], {"lang": "en"}):
            with self.subTest(bad=bad):
                persona = Persona.from_dict({"name": bad, "default_lang": bad})
                self.assertEqual(persona.name, "Satin")
                self.assertEqual(persona.default_lang, "ja")
                self.assertEqual(persona.lang, "ja")
                self.assertTrue(persona.talk())


if __name__ == "__main__":
    unittest.main()
