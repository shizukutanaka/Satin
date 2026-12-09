"""
Regression tests for avatar_loader's legacy-file fallback history loading.

The normal path delegates to avatar_model_store. These tests exercise the
fallback used when that shared store is unavailable or raises, without
constructing a real tkinter GUI.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
sys.path.insert(0, _MAIN)

import avatar_loader  # noqa: E402


class FallbackHistoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._hist = os.path.join(self._tmp, "avatar_history.json")
        with open(self._hist, "w", encoding="utf-8") as f:
            json.dump(["/ok.glb", None, 123, {"x": 1}, True, "/last.glb"], f)

    def tearDown(self):
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _app(self):
        app = object.__new__(avatar_loader.AvatarLoaderApp)
        app.update_history_list = lambda: None
        return app

    def _load_with_store(self, store):
        app = self._app()
        with mock.patch.object(avatar_loader, "HISTORY_FILE", self._hist), \
             mock.patch.object(avatar_loader, "_store", store), \
             self.assertLogs("avatar_loader", level="WARNING") as logs:
            app.load_history()
        return app, logs

    def _assert_warned_and_dropped(self, app, logs):
        self.assertEqual(app.history, ["/ok.glb", "/last.glb"])
        self.assertEqual(len(logs.records), 4)
        self.assertIn("non-string", logs.output[0])

    def test_store_unavailable_fallback_drops_non_string_entries_with_warning(self):
        app, logs = self._load_with_store(None)
        self._assert_warned_and_dropped(app, logs)

    def test_store_exception_fallback_drops_non_string_entries_with_warning(self):
        broken_store = mock.Mock()
        broken_store.load_history.side_effect = RuntimeError("store boom")
        app, logs = self._load_with_store(broken_store)
        self._assert_warned_and_dropped(app, logs)


if __name__ == "__main__":
    unittest.main()
