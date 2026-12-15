"""Regression tests for PluginManager.update_plugin_config input boundaries."""
import os
import sys
import unittest

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
_CONFIG = os.path.join(_MAIN, "config")
sys.path.insert(0, _MAIN)
sys.path.insert(0, _CONFIG)

from plugins import PluginConfig, PluginManager, PluginMetadata, PluginStatus, PluginType  # noqa: E402


class _DummyPlugin:
    def __init__(self):
        self.enable_calls = 0
        self.disable_calls = 0

    def enable(self):
        self.enable_calls += 1
        return True

    def disable(self):
        self.disable_calls += 1


def _manager_with_plugin(initial_enabled):
    manager = PluginManager([])
    instance = _DummyPlugin()
    manager._loaded_plugins["demo"] = instance
    manager._discovered_plugins["demo"] = {"metadata": None}
    manager.plugins["demo"] = PluginConfig(
        enabled=initial_enabled,
        status=PluginStatus.ENABLED if initial_enabled else PluginStatus.LOADED,
    )
    return manager, instance


class UpdatePluginConfigEnabledBoundaryTests(unittest.TestCase):
    def test_truthy_non_bool_enabled_fails_closed_when_currently_disabled(self):
        for bad in ("false", "junk", 1):
            with self.subTest(bad=bad):
                manager, instance = _manager_with_plugin(initial_enabled=False)
                result = manager.update_plugin_config("demo", {"enabled": bad})

                self.assertTrue(result)
                self.assertIs(manager.plugins["demo"].enabled, False)
                self.assertIs(manager.plugins["demo"].status, PluginStatus.LOADED)
                self.assertEqual(instance.enable_calls, 0)
                self.assertEqual(instance.disable_calls, 0)

    def test_truthy_non_bool_enabled_fails_closed_when_currently_enabled(self):
        for bad in ("false", "junk", 1):
            with self.subTest(bad=bad):
                manager, instance = _manager_with_plugin(initial_enabled=True)
                result = manager.update_plugin_config("demo", {"enabled": bad})

                self.assertTrue(result)
                self.assertIs(manager.plugins["demo"].enabled, False)
                self.assertIs(manager.plugins["demo"].status, PluginStatus.LOADED)
                self.assertEqual(instance.enable_calls, 0)
                self.assertEqual(instance.disable_calls, 1)

    def test_valid_bool_enabled_transitions_are_unchanged(self):
        manager, instance = _manager_with_plugin(initial_enabled=False)
        self.assertTrue(manager.update_plugin_config("demo", {"enabled": True}))
        self.assertIs(manager.plugins["demo"].enabled, True)
        self.assertIs(manager.plugins["demo"].status, PluginStatus.ENABLED)
        self.assertEqual(instance.enable_calls, 1)

        manager, instance = _manager_with_plugin(initial_enabled=True)
        self.assertTrue(manager.update_plugin_config("demo", {"enabled": False}))
        self.assertIs(manager.plugins["demo"].enabled, False)
        self.assertIs(manager.plugins["demo"].status, PluginStatus.LOADED)
        self.assertEqual(instance.disable_calls, 1)

    def test_settings_only_update_does_not_change_enabled_state(self):
        manager, instance = _manager_with_plugin(initial_enabled=True)
        result = manager.update_plugin_config("demo", {"settings": {"keep": "me"}})

        self.assertTrue(result)
        self.assertIs(manager.plugins["demo"].enabled, True)
        self.assertIs(manager.plugins["demo"].status, PluginStatus.ENABLED)
        self.assertEqual(manager.plugins["demo"].settings, {"keep": "me"})
        self.assertEqual(instance.enable_calls, 0)
        self.assertEqual(instance.disable_calls, 0)


class PluginMetadataRequiredKeysAndTypeTests(unittest.TestCase):
    def test_valid_type_forms_are_unchanged(self):
        self.assertIs(
            PluginMetadata.from_dict({
                "name": "p",
                "version": "1.0.0",
                "type": "extension",
            }).type,
            PluginType.EXTENSION,
        )
        self.assertIs(
            PluginMetadata.from_dict({
                "name": "p",
                "version": "1.0.0",
                "type": PluginType.CORE,
            }).type,
            PluginType.CORE,
        )

    def test_unknown_type_string_raises_named_value_error(self):
        with self.assertRaisesRegex(ValueError, r"type.*BOGUS"):
            PluginMetadata.from_dict({
                "name": "p",
                "version": "1.0.0",
                "type": "BOGUS",
            })

    def test_non_string_non_enum_type_raises_named_value_error(self):
        for bad in (None, 1, True, ["extension"]):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, r"type.*PluginType"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "type": bad,
                    })

    def test_missing_required_metadata_keys_raise_named_value_error(self):
        cases = (
            ({"version": "1.0.0"}, "name"),
            ({"name": "p"}, "version"),
            ({}, "name.*version"),
        )
        for payload, pattern in cases:
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, pattern):
                    PluginMetadata.from_dict(payload)

    def test_missing_required_dependency_keys_raise_indexed_value_error(self):
        cases = (
            ({"name": "d"}, "version"),
            ({"version": "1.0.0"}, "name"),
        )
        for dependency, key_name in cases:
            with self.subTest(dependency=dependency):
                with self.assertRaisesRegex(ValueError, rf"dependencies\[0\].*{key_name}"):
                    PluginMetadata.from_dict({
                        "name": "p",
                        "version": "1.0.0",
                        "dependencies": [dependency],
                    })


class PluginConfigStatusBoundaryTests(unittest.TestCase):
    def test_unknown_status_raises_field_named_value_error(self):
        with self.assertRaisesRegex(ValueError, r"status.*bogus"):
            PluginConfig.from_dict({"status": "bogus"})


class PluginConfigMetadataRoundTripTests(unittest.TestCase):
    def test_metadata_attached_config_update_path_round_trips(self):
        manager, instance = _manager_with_plugin(initial_enabled=True)
        manager.plugins["demo"].metadata = PluginMetadata.from_dict({
            "name": "demo",
            "version": "1.2.3",
            "description": "realistic plugin metadata",
            "author": "Satin",
            "url": "https://example.invalid/demo",
            "license": "MIT",
            "type": "extension",
            "dependencies": [
                {"name": "base", "version": "1.0.0", "optional": False},
            ],
        })

        result = manager.update_plugin_config("demo", {
            "settings": {"keep": "me", "added": True},
        })

        self.assertTrue(result)
        updated = manager.plugins["demo"]
        self.assertEqual(updated.settings, {"keep": "me", "added": True})
        self.assertIs(updated.enabled, True)
        self.assertIs(updated.status, PluginStatus.ENABLED)
        self.assertEqual(updated.metadata.name, "demo")
        self.assertEqual(updated.metadata.version, "1.2.3")
        self.assertEqual(updated.metadata.description, "realistic plugin metadata")
        self.assertIs(updated.metadata.type, PluginType.EXTENSION)
        self.assertEqual(updated.metadata.dependencies[0].name, "base")
        self.assertEqual(updated.metadata.dependencies[0].version, "1.0.0")
        self.assertIs(updated.metadata.dependencies[0].optional, False)
        self.assertEqual(instance.enable_calls, 0)
        self.assertEqual(instance.disable_calls, 0)

        serialized = updated.to_dict()
        self.assertIsInstance(serialized["metadata"], dict)
        restored = PluginConfig.from_dict(serialized)
        self.assertEqual(restored.metadata.name, "demo")
        self.assertIs(restored.status, PluginStatus.ENABLED)

    def test_non_dict_metadata_raises_field_named_value_error(self):
        bad_values = (
            "not-a-dict",
            1,
            ["name", "version"],
            [("name", "demo"), ("version", "1.0.0")],
            True,
        )
        for bad in bad_values:
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(
                    ValueError,
                    rf"metadata.*dict.*{type(bad).__name__}",
                ):
                    PluginConfig.from_dict({"metadata": bad})


if __name__ == "__main__":
    unittest.main()
