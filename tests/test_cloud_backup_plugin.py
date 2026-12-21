"""Tests for the optional cloud backup plugin's numeric config boundaries.

The google-cloud-storage dependency is optional and absent in the local test
environment, so the module is loaded with a minimal import stub.  These tests
cover only pure retention logic; no cloud API is contacted.
"""
import importlib.util
import math
import os
import sys
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
sys.path.insert(0, _MAIN)


def _load_module():
    google = types.ModuleType("google")
    cloud = types.ModuleType("google.cloud")
    storage = types.SimpleNamespace(Client=object)
    cloud.storage = storage
    google.cloud = cloud
    with patch.dict(sys.modules, {
        "google": google,
        "google.cloud": cloud,
        "google.cloud.storage": storage,
    }):
        spec = importlib.util.spec_from_file_location(
            "cloud_backup_under_test",
            os.path.join(_MAIN, "plugins", "cloud_backup.py"),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


cloud_backup = _load_module()


class _StateBlob:
    def exists(self):
        return False


class _Blob:
    def __init__(self, name, age_days):
        self.name = name
        self.time_created = datetime.now() - timedelta(days=age_days)
        self.deleted = False

    def delete(self):
        self.deleted = True


class _Bucket:
    def __init__(self, blobs=()):
        self.blobs = list(blobs)

    def blob(self, _name):
        return _StateBlob()

    def list_blobs(self):
        return list(self.blobs)


def _make_plugin(settings, bucket):
    config = MagicMock()
    config.get_plugin_config.return_value = settings
    client = MagicMock()
    client.get_bucket.return_value = bucket
    cloud_backup.storage.Client = lambda: client
    with patch.object(cloud_backup, "get_config_manager", return_value=config):
        return cloud_backup.CloudBackupPlugin()


class NonFiniteRetentionConfigTests(unittest.TestCase):
    """Regression: JSON 1e999/NaN in cloud_backup.max_backups became inf/nan
    and was used as a slice index, so the broad cleanup handler silently left
    every remote backup in place.  inf/nan max_age_days likewise made the age
    comparison unusable.  Both must fall back to their documented defaults."""

    def _settings(self, bad):
        return {
            "bucket_name": "bucket",
            "schedule": "daily",
            "max_age_days": bad,
            "max_backups": bad,
        }

    def test_nonfinite_retention_values_fall_back_to_defaults(self):
        for bad in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(bad=bad):
                plugin = _make_plugin(self._settings(bad), _Bucket())
                self.assertEqual(plugin.max_age, 30)
                self.assertEqual(plugin.max_backups, 10)
                self.assertTrue(math.isfinite(plugin.max_age))

    def test_nonfinite_retention_values_do_not_disable_cleanup(self):
        for bad in (float("inf"), float("nan")):
            with self.subTest(bad=bad):
                blobs = [_Blob(f"backup_{i}.zip", 31 + i) for i in range(12)]
                bucket = _Bucket(blobs)
                plugin = _make_plugin(self._settings(bad), bucket)
                plugin._cleanup_old_backups()
                # fallback max_backups=10: with 12 backups, the two candidates
                # beyond retention are older than fallback max_age_days=30.
                self.assertEqual(sum(blob.deleted for blob in blobs), 2)

    def test_finite_retention_values_still_apply(self):
        settings = self._settings(3)
        settings["max_age_days"] = 20
        settings["max_backups"] = 7
        plugin = _make_plugin(settings, _Bucket())
        self.assertEqual(plugin.max_age, 20)
        self.assertEqual(plugin.max_backups, 7)


if __name__ == "__main__":
    unittest.main()
