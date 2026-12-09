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
import avatar_model_store  # noqa: E402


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
        self.assertEqual(len(logs.records), 5)
        self.assertTrue(any("non-string" in m for m in logs.output))

    def test_store_unavailable_fallback_drops_non_string_entries_with_warning(self):
        app, logs = self._load_with_store(None)
        self._assert_warned_and_dropped(app, logs)
        self.assertTrue(any("store is unavailable" in m for m in logs.output))
        self.assertTrue(any(self._hist in m for m in logs.output))

    def test_store_exception_fallback_drops_non_string_entries_with_warning(self):
        broken_store = mock.Mock()
        broken_store.load_history.side_effect = RuntimeError("store boom")
        app, logs = self._load_with_store(broken_store)
        self._assert_warned_and_dropped(app, logs)
        self.assertTrue(any("store load failed" in m for m in logs.output))
        self.assertTrue(any("store boom" in m for m in logs.output))

    def test_store_save_failure_warns_before_writing_fallback(self):
        app = self._app()
        app.history = ["/old.glb"]
        broken_store = mock.Mock()
        broken_store.save_selection.side_effect = OSError("store unwritable")
        with mock.patch.object(avatar_loader, "HISTORY_FILE", self._hist), \
             mock.patch.object(avatar_loader, "_store", broken_store), \
             self.assertLogs("avatar_loader", level="WARNING") as logs:
            app.add_history("/new.glb")

        self.assertEqual(app.history, ["/new.glb", "/old.glb"])
        with open(self._hist, encoding="utf-8") as f:
            self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])
        self.assertTrue(any("Shared avatar history store save failed" in m for m in logs.output))
        self.assertTrue(any(self._hist in m for m in logs.output))

    def test_store_unavailable_save_warns_before_writing_fallback(self):
        app = self._app()
        app.history = ["/old.glb"]
        with mock.patch.object(avatar_loader, "HISTORY_FILE", self._hist), \
             mock.patch.object(avatar_loader, "_store", None), \
             self.assertLogs("avatar_loader", level="WARNING") as logs:
            app.add_history("/new.glb")

        self.assertEqual(app.history, ["/new.glb", "/old.glb"])
        self.assertTrue(any("store is unavailable" in m for m in logs.output))

    def test_fallback_mirror_write_failure_does_not_break_legacy_fallback(self):
        app = self._app()
        app.history = ["/old.glb"]
        broken_store = mock.Mock()
        broken_store.save_selection.side_effect = OSError("store unwritable")
        broken_store.fallback_history_path.side_effect = OSError("mirror unavailable")
        with mock.patch.object(avatar_loader, "HISTORY_FILE", self._hist), \
             mock.patch.object(avatar_loader, "_store", broken_store), \
             self.assertLogs("avatar_loader", level="WARNING") as logs:
            app.add_history("/new.glb")

        with open(self._hist, encoding="utf-8") as f:
            self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])
        self.assertTrue(any("fallback mirror write" in m for m in logs.output))

    def test_fallback_mirror_is_discovered_after_cwd_change(self):
        config_dir = os.path.join(self._tmp, "config")
        os.makedirs(config_dir)
        canonical = os.path.join(config_dir, "avatar_history.json")
        with open(canonical, "w", encoding="utf-8") as f:
            json.dump(["/old.glb"], f)
        os.utime(canonical, (1000, 1000))
        cwd_a = os.path.join(self._tmp, "cwd-a")
        cwd_b = os.path.join(self._tmp, "cwd-b")
        os.mkdir(cwd_a)
        os.mkdir(cwd_b)
        original_cwd = os.getcwd()
        app = self._app()
        app.history = ["/old.glb"]

        try:
            with mock.patch.object(avatar_model_store, "history_path", lambda: canonical), \
                 mock.patch.object(avatar_model_store, "_repo_root", lambda: self._tmp), \
                 mock.patch.object(avatar_loader, "_store", avatar_model_store):
                os.chdir(cwd_a)
                with mock.patch.object(
                    avatar_model_store,
                    "save_selection",
                    side_effect=OSError("store unwritable"),
                ), self.assertLogs("avatar_loader", level="WARNING"):
                    app.add_history("/new.glb")

                self.assertTrue(os.path.exists(os.path.join(cwd_a, "avatar_history.json")))
                mirror = avatar_model_store.fallback_history_path()
                self.assertTrue(os.path.exists(mirror))
                with open(mirror, encoding="utf-8") as f:
                    self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])
                self.assertFalse(
                    os.path.exists(avatar_model_store.last_resort_fallback_history_path())
                )

                os.chdir(cwd_b)
                self.assertFalse(os.path.exists("avatar_history.json"))
                next_app = self._app()
                with self.assertLogs("avatar_model_store", level="WARNING") as logs:
                    next_app.load_history()
        finally:
            os.chdir(original_cwd)

        self.assertEqual(next_app.history, ["/new.glb", "/old.glb"])
        self.assertTrue(any("Reconciled avatar history fallback" in m for m in logs.output))
        with open(canonical, encoding="utf-8") as f:
            self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])

    def test_last_resort_mirror_survives_config_failure_and_cwd_change(self):
        config_dir = os.path.join(self._tmp, "config")
        os.makedirs(config_dir)
        canonical = os.path.join(config_dir, "avatar_history.json")
        with open(canonical, "w", encoding="utf-8") as f:
            json.dump(["/old.glb"], f)
        os.utime(canonical, (1000, 1000))
        blocker = os.path.join(self._tmp, "not-a-directory")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("blocks config mirror creation")
        unwritable_mirror = os.path.join(blocker, "avatar_history.fallback.json")
        cwd_a = os.path.join(self._tmp, "cwd-a")
        cwd_b = os.path.join(self._tmp, "cwd-b")
        os.mkdir(cwd_a)
        os.mkdir(cwd_b)
        original_cwd = os.getcwd()
        app = self._app()
        app.history = ["/old.glb"]

        try:
            with mock.patch.object(avatar_model_store, "history_path", lambda: canonical), \
                 mock.patch.object(avatar_model_store, "_repo_root", lambda: self._tmp), \
                 mock.patch.object(
                     avatar_model_store, "fallback_history_path", lambda: unwritable_mirror
                 ), \
                 mock.patch.object(avatar_loader, "_store", avatar_model_store):
                os.chdir(cwd_a)
                with mock.patch.object(
                    avatar_model_store,
                    "save_selection",
                    side_effect=OSError("store unwritable"),
                ), self.assertLogs("avatar_loader", level="WARNING") as write_logs:
                    app.add_history("/new.glb")

                last_resort = avatar_model_store.last_resort_fallback_history_path()
                self.assertTrue(os.path.exists(last_resort))
                with open(last_resort, encoding="utf-8") as f:
                    self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])
                self.assertTrue(any("fallback mirror write" in m for m in write_logs.output))

                os.chdir(cwd_b)
                self.assertFalse(os.path.exists("avatar_history.json"))
                next_app = self._app()
                with self.assertLogs("avatar_model_store", level="WARNING") as logs:
                    next_app.load_history()
        finally:
            os.chdir(original_cwd)

        self.assertEqual(next_app.history, ["/new.glb", "/old.glb"])
        self.assertTrue(any("Reconciled avatar history fallback" in m for m in logs.output))
        with open(canonical, encoding="utf-8") as f:
            self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])

    def test_fallback_written_selection_is_reconciled_on_next_store_load(self):
        canonical = os.path.join(self._tmp, "canonical_avatar_history.json")
        fallback = os.path.join(self._tmp, "fallback_avatar_history.json")
        with open(canonical, "w", encoding="utf-8") as f:
            json.dump(["/old.glb"], f)
        os.utime(canonical, (1000, 1000))

        app = self._app()
        with mock.patch.object(avatar_model_store, "history_path", lambda: canonical), \
             mock.patch.object(avatar_model_store, "_repo_root", lambda: self._tmp), \
             mock.patch.object(avatar_model_store, "_legacy_cwd_path", lambda: fallback), \
             mock.patch.object(avatar_loader, "HISTORY_FILE", fallback), \
             mock.patch.object(avatar_loader, "_store", avatar_model_store):
            app.load_history()
            self.assertEqual(app.history, ["/old.glb"])

            with mock.patch.object(
                avatar_model_store,
                "save_selection",
                side_effect=OSError("store unwritable"),
            ), self.assertLogs("avatar_loader", level="WARNING"):
                app.add_history("/new.glb")

            self.assertEqual(app.history, ["/new.glb", "/old.glb"])
            with open(canonical, encoding="utf-8") as f:
                self.assertEqual(json.load(f), ["/old.glb"])

            next_app = self._app()
            with self.assertLogs("avatar_model_store", level="WARNING") as logs:
                next_app.load_history()

        self.assertEqual(next_app.history, ["/new.glb", "/old.glb"])
        self.assertTrue(any("Reconciled avatar history fallback" in m for m in logs.output))
        with open(canonical, encoding="utf-8") as f:
            self.assertEqual(json.load(f), ["/new.glb", "/old.glb"])


if __name__ == "__main__":
    unittest.main()
