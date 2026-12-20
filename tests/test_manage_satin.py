"""
Unit tests for manage_satin — the batch management CLI.

Covers: validate_configs (success/error/empty), mood subcommands,
log subcommands, backup list, and the argparse main() dispatcher.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
sys.path.insert(0, _MAIN)

import manage_satin


# --------------------------------------------------------------------------- #
# validate_configs
# --------------------------------------------------------------------------- #
class ValidateConfigsTests(unittest.TestCase):
    def _write(self, d: str, name: str, content: str) -> str:
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_valid_json_returns_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "a.json", '{"key": "value"}')
            errors = manage_satin.validate_configs(d)
        self.assertEqual(errors, [])

    def test_invalid_json_returns_error(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "bad.json", "{not valid json")
            errors = manage_satin.validate_configs(d)
        self.assertEqual(len(errors), 1)
        self.assertIn("bad.json", errors[0])

    def test_empty_dir_returns_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            errors = manage_satin.validate_configs(d)
        self.assertEqual(errors, [])

    def test_multiple_files_all_valid(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(3):
                self._write(d, f"cfg{i}.json", f'{{"n": {i}}}')
            errors = manage_satin.validate_configs(d)
        self.assertEqual(errors, [])

    def test_mixed_valid_and_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "good.json", '{}')
            self._write(d, "bad.json", 'oops')
            errors = manage_satin.validate_configs(d)
        self.assertEqual(len(errors), 1)


class PersonaSemanticValidationTests(unittest.TestCase):
    """validate_configs performs semantic checks on persona.json."""

    def _write(self, d: str, name: str, content: str) -> str:
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_valid_persona_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "persona.json",
                        '{"name": "Satin", "default_lang": "ja", '
                        '"responses": {"ja": {"rules": ['
                        '{"keywords": ["hi"], "replies": ["yo"]}], "fallback": ["ok"]}}}')
            errors = manage_satin.validate_configs(d)
        self.assertEqual(errors, [])

    def test_rule_not_dict_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "persona.json",
                        '{"name": "S", "responses": {"ja": {"rules": ["notadict"]}}}')
            errors = manage_satin.validate_configs(d)
        self.assertTrue(any("rules[0]" in e for e in errors))

    def test_invalid_persona_syntax_still_caught(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "persona.json", "{bad json")
            errors = manage_satin.validate_configs(d)
        self.assertTrue(any("persona.json" in e for e in errors))


class MoodConfigSemanticValidationTests(unittest.TestCase):
    """validate_configs performs semantic checks on mood_config.json."""

    def _write(self, d: str, name: str, content: str) -> str:
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_valid_mood_config_no_errors(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "mood_config.json",
                        '{"positive": {"ja": ["good"]}, "negative": {"ja": ["bad"]}}')
            errors = manage_satin.validate_configs(d)
        self.assertEqual(errors, [])

    def test_positive_not_dict_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "mood_config.json", '{"positive": ["notdict"]}')
            errors = manage_satin.validate_configs(d)
        self.assertTrue(any("positive" in e for e in errors))

    def test_words_not_list_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            self._write(d, "mood_config.json", '{"negative": {"ja": "notalist"}}')
            errors = manage_satin.validate_configs(d)
        self.assertTrue(any("negative.ja" in e for e in errors))


# --------------------------------------------------------------------------- #
# mood subcommands
# --------------------------------------------------------------------------- #
class MoodShowTests(unittest.TestCase):
    def test_show_prints_score(self):
        import mood as _mood
        _mood.reset_mood_tracker()
        tmp = tempfile.mkdtemp()
        try:
            mood_path = os.path.join(tmp, "mood.json")
            with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                out = []
                with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                    manage_satin.cmd_mood_show()
            self.assertTrue(any("好感度スコア" in line for line in out))
            self.assertTrue(any("/100" in line for line in out))
        finally:
            _mood.reset_mood_tracker()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


class MoodResetTests(unittest.TestCase):
    def test_reset_sets_neutral(self):
        import mood as _mood
        _mood.reset_mood_tracker()
        tracker = _mood.get_mood_tracker()
        tracker.affinity = 90
        tracker.interactions = 5
        tmp = tempfile.mkdtemp()
        try:
            mood_path = os.path.join(tmp, "mood.json")
            with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                out = []
                with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                    manage_satin.cmd_mood_reset()
            # After reset the tracker is wiped; re-get gives neutral
            _mood.reset_mood_tracker()
            fresh = _mood.MoodTracker.from_dict(json.loads(open(mood_path).read()))
            self.assertEqual(fresh.affinity, _mood.AFFINITY_START)
            self.assertEqual(fresh.interactions, 0)
            self.assertTrue(any("ニュートラル" in line for line in out))
        finally:
            _mood.reset_mood_tracker()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


class MoodExportTests(unittest.TestCase):
    def test_export_writes_json(self):
        import mood as _mood
        _mood.reset_mood_tracker()
        tracker = _mood.get_mood_tracker()
        tracker.affinity = 75
        tmp = tempfile.mkdtemp()
        try:
            dest = os.path.join(tmp, "export.json")
            manage_satin.cmd_mood_export(dest)
            self.assertTrue(os.path.exists(dest))
            data = json.loads(open(dest).read())
            self.assertIn("affinity", data)
        finally:
            _mood.reset_mood_tracker()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_failed_export_preserves_preexisting_destination(self):
        import mood as _mood
        _mood.reset_mood_tracker()
        tmp = tempfile.mkdtemp()
        try:
            dest = os.path.join(tmp, "export.json")
            with open(dest, "w", encoding="utf-8") as f:
                f.write("preexisting-export")
            with mock.patch("fsutil.atomic_write_text", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    manage_satin.cmd_mood_export(dest)
            with open(dest, encoding="utf-8") as f:
                self.assertEqual(f.read(), "preexisting-export")
        finally:
            _mood.reset_mood_tracker()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- #
# log subcommands
# --------------------------------------------------------------------------- #
class LogShowTests(unittest.TestCase):
    def setUp(self):
        from conversation_log import ConversationLog, reset_conversation_log
        reset_conversation_log()
        self._tmp = tempfile.mkdtemp()
        self._log = ConversationLog(os.path.join(self._tmp, "c.jsonl"))

    def tearDown(self):
        from conversation_log import reset_conversation_log
        reset_conversation_log()
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_show_prints_history(self):
        import conversation_log as _cl
        with mock.patch.object(_cl, "_conversation_log", self._log, create=True):
            self._log.log_exchange("hello", "hi")
            out = []
            with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                manage_satin.cmd_log_show(n=10)
            self.assertTrue(any("hello" in line or "hi" in line for line in out))

    def test_show_empty_log(self):
        import conversation_log as _cl
        with mock.patch.object(_cl, "_conversation_log", self._log, create=True):
            out = []
            with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                manage_satin.cmd_log_show(n=10)
            self.assertTrue(any("空" in line for line in out))

    def test_negative_n_rejected_not_reported_as_empty(self):
        """Regression: cmd_log_show(-5) used to silently print '(会話ログが空です)'
        even when the log had entries, because ConversationLog.recent(n<=0)
        returns []. A negative -n must be rejected with a clear error instead
        of masquerading as an empty log."""
        import conversation_log as _cl
        with mock.patch.object(_cl, "_conversation_log", self._log, create=True):
            self._log.log_exchange("hello", "hi")
            out = []
            with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                with self.assertRaises(SystemExit):
                    manage_satin.cmd_log_show(n=-5)
            self.assertFalse(
                any("空" in line for line in out),
                "Negative -n must not be reported as an empty log; "
                "old bug: recent(-5) returned [] and printed '(会話ログが空です)'.",
            )
            self.assertTrue(any("ERROR" in line for line in out))

    def test_zero_n_rejected(self):
        with self.assertRaises(SystemExit):
            manage_satin.cmd_log_show(n=0)


class LogExportTests(unittest.TestCase):
    def setUp(self):
        from conversation_log import ConversationLog, reset_conversation_log
        reset_conversation_log()
        self._tmp = tempfile.mkdtemp()
        self._log = ConversationLog(os.path.join(self._tmp, "c.jsonl"))

    def tearDown(self):
        from conversation_log import reset_conversation_log
        reset_conversation_log()
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_export_writes_json(self):
        import conversation_log as _cl
        with mock.patch.object(_cl, "_conversation_log", self._log, create=True):
            self._log.log_exchange("test", "reply")
            dest = os.path.join(self._tmp, "export.json")
            manage_satin.cmd_log_export(dest)
            data = json.loads(open(dest).read())
            self.assertIsInstance(data, list)
            self.assertGreater(len(data), 0)


    def test_failed_export_preserves_preexisting_destination(self):
        import conversation_log as _cl
        with mock.patch.object(_cl, "_conversation_log", self._log, create=True):
            self._log.log_exchange("test", "reply")
            dest = os.path.join(self._tmp, "export.json")
            with open(dest, "w", encoding="utf-8") as f:
                f.write("preexisting-export")
            with mock.patch("fsutil.atomic_write_text", side_effect=OSError("disk full")):
                with self.assertRaises(SystemExit):
                    manage_satin.cmd_log_export(dest)
            with open(dest, encoding="utf-8") as f:
                self.assertEqual(f.read(), "preexisting-export")


# --------------------------------------------------------------------------- #
# backup list
# --------------------------------------------------------------------------- #
class BackupListTests(unittest.TestCase):
    def test_missing_dir_prints_message(self):
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
            manage_satin.cmd_backup_list("/nonexistent_dir_xyz_42")
        self.assertTrue(any("見つかりません" in line for line in out))

    def test_lists_gz_and_json_files(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "snapshot.gz"), "w").close()
            open(os.path.join(d, "report.json"), "w").close()
            open(os.path.join(d, "ignored.txt"), "w").close()
            out = []
            with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                manage_satin.cmd_backup_list(d)
            combined = "\n".join(out)
            self.assertIn("snapshot.gz", combined)
            self.assertIn("report.json", combined)
            self.assertNotIn("ignored.txt", combined)


class BackupRestoreTests(unittest.TestCase):
    """cmd_backup_restore must extract config/ and log files from a sync backup zip."""

    def setUp(self):
        import zipfile
        self._tmp = tempfile.mkdtemp()
        self._dest = tempfile.mkdtemp()
        self._zipfile_mod = zipfile
        # Build a minimal backup zip
        self._zip = os.path.join(self._tmp, "backup_test.zip")
        with zipfile.ZipFile(self._zip, "w") as zf:
            zf.writestr("config/persona.json", '{"name": "Satin"}')
            zf.writestr("config/plugins/break_reminder.json", '{"enabled": true}')
            zf.writestr("avatar_event_log.jsonl", '{"event_type":"user_comment"}\n')

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)
        shutil.rmtree(self._dest, ignore_errors=True)

    def test_restore_extracts_config_files(self):
        with mock.patch("builtins.input", return_value="y"):
            manage_satin.cmd_backup_restore(self._zip, self._dest)
        self.assertTrue(
            os.path.exists(os.path.join(self._dest, "config", "persona.json"))
        )
        self.assertTrue(
            os.path.exists(os.path.join(self._dest, "config", "plugins", "break_reminder.json"))
        )

    def test_restore_extracts_log_file(self):
        with mock.patch("builtins.input", return_value="y"):
            manage_satin.cmd_backup_restore(self._zip, self._dest)
        self.assertTrue(
            os.path.exists(os.path.join(self._dest, "avatar_event_log.jsonl"))
        )

    def test_cancel_does_not_extract(self):
        with mock.patch("builtins.input", return_value="n"):
            manage_satin.cmd_backup_restore(self._zip, self._dest)
        self.assertFalse(
            os.path.exists(os.path.join(self._dest, "config", "persona.json"))
        )

    def test_closed_stdin_does_not_crash_or_extract(self):
        """Regression: EOFError from input() (closed stdin) must be treated
        as cancel, not propagate as an unhandled traceback."""
        with mock.patch("builtins.input", side_effect=EOFError):
            manage_satin.cmd_backup_restore(self._zip, self._dest)  # must not raise
        self.assertFalse(
            os.path.exists(os.path.join(self._dest, "config", "persona.json"))
        )

    def test_missing_zip_exits(self):
        with self.assertRaises(SystemExit):
            manage_satin.cmd_backup_restore(os.path.join(self._tmp, "nope.zip"), self._dest)

    def test_non_satin_zip_exits(self):
        empty_zip = os.path.join(self._tmp, "empty.zip")
        with self._zipfile_mod.ZipFile(empty_zip, "w"):
            pass  # empty zip
        with self.assertRaises(SystemExit):
            with mock.patch("builtins.input", return_value="y"):
                manage_satin.cmd_backup_restore(empty_zip, self._dest)

    def test_traversal_entries_are_skipped(self):
        """Path traversal entries (../../etc/passwd) must not be extracted."""
        malicious_zip = os.path.join(self._tmp, "malicious.zip")
        with self._zipfile_mod.ZipFile(malicious_zip, "w") as zf:
            zf.writestr("config/good.json", "{}")
            zf.writestr("../../evil.txt", "pwned")
        with mock.patch("builtins.input", return_value="y"):
            manage_satin.cmd_backup_restore(malicious_zip, self._dest)
        self.assertTrue(os.path.exists(os.path.join(self._dest, "config", "good.json")))
        # The traversal path must NOT have been written
        evil_path = os.path.normpath(os.path.join(self._dest, "../../evil.txt"))
        self.assertFalse(os.path.exists(evil_path))

    def test_corrupt_member_does_not_overwrite_existing_files(self):
        """A bad zip member must fail before touching the restore destination."""
        import struct
        corrupt_zip = os.path.join(self._tmp, "corrupt.zip")
        with self._zipfile_mod.ZipFile(corrupt_zip, "w", compression=self._zipfile_mod.ZIP_STORED) as zf:
            zf.writestr("config/persona.json", '{"name":"restored"}')
            zf.writestr("avatar_event_log.jsonl", "x" * 128)
        data = bytearray(open(corrupt_zip, "rb").read())
        with self._zipfile_mod.ZipFile(corrupt_zip) as zf:
            info = zf.getinfo("avatar_event_log.jsonl")
            off = info.header_offset
        name_len, extra_len = struct.unpack_from("<HH", data, off + 26)
        data[off + 30 + name_len + extra_len] ^= 0xFF
        open(corrupt_zip, "wb").write(data)

        existing = os.path.join(self._dest, "config", "persona.json")
        os.makedirs(os.path.dirname(existing), exist_ok=True)
        with open(existing, "wb") as f:
            f.write(b'{"name":"original"}')

        with mock.patch("builtins.input", return_value="y"), \
                self.assertRaises(SystemExit):
            manage_satin.cmd_backup_restore(corrupt_zip, self._dest)
        with open(existing, "rb") as f:
            self.assertEqual(f.read(), b'{"name":"original"}')
        self.assertFalse(os.path.exists(os.path.join(self._dest, "avatar_event_log.jsonl")))

    def test_directory_entries_in_zip_do_not_crash(self):
        """Zip files with directory entries (ending in '/') must be skipped, not crash.

        Standard zip tools (zip(1), Windows Explorer) add directory entries.
        Before the fix, open(dest_path, 'wb') raised IsADirectoryError when
        dest_path already existed as a directory.
        """
        import zipfile
        dir_zip = os.path.join(self._tmp, "with_dirs.zip")
        with zipfile.ZipFile(dir_zip, "w") as zf:
            # Explicit directory entry (what 'zip -r' and similar tools add)
            zf.mkdir("config") if hasattr(zf, "mkdir") else zf.writestr("config/", "")
            zf.writestr("config/persona.json", '{"name": "Satin"}')
            zf.writestr("avatar_event_log.jsonl", '{"event_type":"user_comment"}\n')

        with mock.patch("builtins.input", return_value="y"):
            # Must not raise IsADirectoryError
            manage_satin.cmd_backup_restore(dir_zip, self._dest)

        # Files must still be extracted correctly
        self.assertTrue(os.path.exists(os.path.join(self._dest, "config", "persona.json")))


# --------------------------------------------------------------------------- #
# main() dispatcher
# --------------------------------------------------------------------------- #
class MainDispatcherTests(unittest.TestCase):
    def test_no_args_prints_help_and_returns_0(self):
        rc = manage_satin.main([])
        self.assertEqual(rc, 0)

    def test_validate_ok_returns_0(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "ok.json"), "w") as f:
                f.write("{}")
            rc = manage_satin.main(["validate", "--config-dir", d])
        self.assertEqual(rc, 0)

    def test_validate_bad_returns_1(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "bad.json"), "w") as f:
                f.write("not json")
            rc = manage_satin.main(["validate", "--config-dir", d])
        self.assertEqual(rc, 1)

    def test_mood_no_subcommand_returns_1(self):
        rc = manage_satin.main(["mood"])
        self.assertEqual(rc, 1)

    def test_mood_usage_message_lists_import(self):
        """Regression: usage text omitted 'import' even though it's a real,
        dispatched subcommand (mood_cmd == 'import' -> cmd_mood_import)."""
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
            manage_satin.main(["mood"])
        self.assertTrue(
            any("import" in line for line in out),
            "Usage message must list 'import' as a valid mood subcommand.",
        )

    def test_log_no_subcommand_returns_1(self):
        rc = manage_satin.main(["log"])
        self.assertEqual(rc, 1)

    def test_backup_no_subcommand_returns_1(self):
        rc = manage_satin.main(["backup"])
        self.assertEqual(rc, 1)

    def test_persona_no_subcommand_returns_1(self):
        rc = manage_satin.main(["persona"])
        self.assertEqual(rc, 1)

    def test_persona_show_returns_0(self):
        rc = manage_satin.main(["persona", "show"])
        self.assertEqual(rc, 0)

    def test_summary_returns_0(self):
        rc = manage_satin.main(["summary"])
        self.assertEqual(rc, 0)

    def test_summary_yesterday_returns_0(self):
        rc = manage_satin.main(["summary", "--yesterday"])
        self.assertEqual(rc, 0)

    def test_summary_en_returns_0(self):
        rc = manage_satin.main(["summary", "--lang", "en"])
        self.assertEqual(rc, 0)


class SummaryCommandTests(unittest.TestCase):
    def test_cmd_summary_prints_date(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            manage_satin.cmd_summary(lang="ja")
        output = buf.getvalue()
        self.assertIn("サマリー", output)

    def test_cmd_summary_prints_interaction_count(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            manage_satin.cmd_summary(lang="ja")
        output = buf.getvalue()
        self.assertIn("合計やりとり", output)


class MoodImportTests(unittest.TestCase):
    def test_import_updates_tracker(self):
        import mood as _mood
        _mood.reset_mood_tracker()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "mood_export.json")
                with open(src, "w") as f:
                    json.dump({"affinity": 80.0, "interactions": 42, "last_interaction_time": 0.0}, f)
                mood_path = os.path.join(tmp, "mood.json")
                from unittest import mock
                with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                    manage_satin.cmd_mood_import(src)
                tracker = _mood.get_mood_tracker()
                self.assertAlmostEqual(tracker.affinity, 80.0, places=1)
                self.assertEqual(tracker.interactions, 42)
        finally:
            _mood.reset_mood_tracker()

    def test_import_null_values_use_defaults(self):
        """Null JSON values must not raise TypeError — dict.get(key, default) returns
        None (not the default) when the key is present with a null value."""
        import mood as _mood
        _mood.reset_mood_tracker()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "mood_null.json")
                with open(src, "w") as f:
                    json.dump({"affinity": None, "interactions": None, "last_interaction_time": None}, f)
                mood_path = os.path.join(tmp, "mood.json")
                from unittest import mock
                with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                    # Must not raise TypeError
                    manage_satin.cmd_mood_import(src)
                tracker = _mood.get_mood_tracker()
                # Falls back to AFFINITY_START and 0
                from mood import AFFINITY_START
                self.assertAlmostEqual(tracker.affinity, float(AFFINITY_START), places=1)
                self.assertEqual(tracker.interactions, 0)
        finally:
            _mood.reset_mood_tracker()

    def test_import_string_affinity_exits(self):
        """Non-numeric string affinity must call sys.exit(1) gracefully."""
        import mood as _mood
        _mood.reset_mood_tracker()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = os.path.join(tmp, "mood_bad.json")
                with open(src, "w") as f:
                    json.dump({"affinity": "not_a_number"}, f)
                mood_path = os.path.join(tmp, "mood.json")
                from unittest import mock
                with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                    with self.assertRaises(SystemExit) as cm:
                        manage_satin.cmd_mood_import(src)
                    self.assertEqual(cm.exception.code, 1)
        finally:
            _mood.reset_mood_tracker()

    def test_export_then_import_round_trip_preserves_all_fields(self):
        """Regression: cmd_mood_import only restored affinity/interactions/
        last_interaction_time, but the subsequent tracker.save() persists
        to_dict()'s full 11 fields — silently overwriting first_interaction_time,
        last_anniversary_days, confession_done, last_login_date, login_streak,
        gift_history, daily_gain_date, and daily_gain_total with whatever the
        live singleton happened to hold. A plain export->import round trip must
        preserve every field, not just the first three."""
        import mood as _mood
        _mood.reset_mood_tracker()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                mood_path = os.path.join(tmp, "mood.json")
                from unittest import mock
                with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                    tracker = _mood.get_mood_tracker()
                    tracker.affinity = 55.0
                    tracker.interactions = 7
                    tracker._first_interaction_time = 111.0
                    tracker._last_anniversary_days = 30
                    tracker._confession_done = True
                    tracker._last_login_date = "2026-01-01"
                    tracker._login_streak = 5
                    tracker._gift_history = {"flower": "2026-01-01"}
                    tracker._daily_gain_date = "2026-01-02"
                    tracker._daily_gain_total = 12.5

                    export_path = os.path.join(tmp, "export.json")
                    manage_satin.cmd_mood_export(export_path)

                    # Simulate a fresh process: a tracker with different
                    # in-memory state before the import runs.
                    _mood.reset_mood_tracker()
                    with mock.patch.object(_mood, "_default_mood_path", lambda: mood_path):
                        fresh = _mood.get_mood_tracker()
                        fresh._gift_history = {"different": "value"}
                        manage_satin.cmd_mood_import(export_path)

                    restored = _mood.get_mood_tracker()
                    self.assertAlmostEqual(restored.affinity, 55.0, places=1)
                    self.assertEqual(restored.interactions, 7)
                    self.assertAlmostEqual(restored._first_interaction_time, 111.0, places=1)
                    self.assertEqual(restored._last_anniversary_days, 30)
                    self.assertTrue(restored._confession_done)
                    self.assertEqual(restored._last_login_date, "2026-01-01")
                    self.assertEqual(restored._login_streak, 5)
                    self.assertEqual(restored._gift_history, {"flower": "2026-01-01"})
                    self.assertEqual(restored._daily_gain_date, "2026-01-02")
                    self.assertAlmostEqual(restored._daily_gain_total, 12.5, places=1)
        finally:
            _mood.reset_mood_tracker()


class LogCsvTests(unittest.TestCase):
    def test_csv_export_creates_file(self):
        from conversation_log import ConversationLog, reset_conversation_log
        reset_conversation_log()
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "events.jsonl")
            log = ConversationLog(log_path)
            log.log_exchange("hello", "hi")
            dest = os.path.join(tmp, "conv.csv")
            from unittest import mock
            import conversation_log as _cl
            with mock.patch.object(_cl, "DEFAULT_LOGFILE", log_path), \
                 mock.patch.object(manage_satin, "_ROOT", tmp):
                manage_satin.cmd_log_csv(dest)
            self.assertTrue(os.path.exists(dest))
            content = open(dest, encoding="utf-8-sig").read()
            self.assertIn("timestamp", content)
            self.assertIn("hello", content)


    def test_failed_csv_export_preserves_preexisting_destination(self):
        from conversation_log import ConversationLog, reset_conversation_log
        reset_conversation_log()
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "events.jsonl")
            log = ConversationLog(log_path)
            log.log_exchange("hello", "hi")
            dest = os.path.join(tmp, "conv.csv")
            with open(dest, "w", encoding="utf-8") as f:
                f.write("preexisting-backup")
            from unittest import mock
            import conversation_log as _cl
            with mock.patch.object(_cl, "DEFAULT_LOGFILE", log_path),                  mock.patch.object(manage_satin, "_ROOT", tmp),                  mock.patch("fsutil.atomic_write_text", side_effect=OSError("disk full")):
                with self.assertRaises(SystemExit):
                    manage_satin.cmd_log_csv(dest)
            with open(dest, encoding="utf-8") as f:
                self.assertEqual(f.read(), "preexisting-backup")


class PersonaShowTests(unittest.TestCase):
    def test_persona_show_prints_name(self, capsys=None):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            manage_satin.cmd_persona_show()
        out = buf.getvalue()
        self.assertTrue(len(out) > 0)


class PersonaRespondTests(unittest.TestCase):
    def _run(self, *args):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            manage_satin.cmd_persona_respond(*args)
        return buf.getvalue()

    def test_respond_prints_reply(self):
        out = self._run("こんにちは")
        # Should print "Name: reply" — non-empty and contains a colon
        self.assertTrue(len(out.strip()) > 0)
        self.assertIn(":", out)

    def test_respond_with_level(self):
        out = self._run("こんにちは", "close")
        self.assertTrue(len(out.strip()) > 0)

    def test_respond_main_dispatch(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = manage_satin.main(["persona", "respond", "こんにちは"])
        self.assertEqual(rc, 0)
        self.assertTrue(len(buf.getvalue().strip()) > 0)


class ConfirmHelperTests(unittest.TestCase):
    """Regression: cmd_log_clear/cmd_backup_restore/cmd_data_purge called bare
    input() directly for their y/N confirmation. If stdin is closed
    (cron/systemd/CI/`< /dev/null`), input() raises EOFError, which the
    surrounding `except ImportError` blocks never caught — an unhandled
    traceback instead of the tool's usual graceful cancel/error messaging.
    Ctrl+D/Ctrl+C (EOFError/KeyboardInterrupt) must both be treated as "no."
    """

    def test_eof_is_treated_as_no(self):
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(manage_satin._confirm("proceed? [y/N]: "))

    def test_keyboard_interrupt_is_treated_as_no(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            self.assertFalse(manage_satin._confirm("proceed? [y/N]: "))

    def test_y_returns_true(self):
        with mock.patch("builtins.input", return_value="y"):
            self.assertTrue(manage_satin._confirm("proceed? [y/N]: "))

    def test_n_returns_false(self):
        with mock.patch("builtins.input", return_value="n"):
            self.assertFalse(manage_satin._confirm("proceed? [y/N]: "))

    def test_uppercase_y_returns_true(self):
        with mock.patch("builtins.input", return_value="Y"):
            self.assertTrue(manage_satin._confirm("proceed? [y/N]: "))


class LogClearTests(unittest.TestCase):
    """cmd_log_clear must truncate the live log AND delete rotated .gz archives.
    Previously it used log._path (AttributeError) and ignored archives, leaving
    old private conversation data on disk after a "clear."
    """

    def setUp(self):
        import gzip
        from conversation_log import reset_conversation_log, ConversationLog
        self._gzip = gzip
        self._tmp = tempfile.mkdtemp()
        self._logfile = os.path.join(self._tmp, "events.jsonl")
        # Write some events so the file exists
        with open(self._logfile, "w", encoding="utf-8") as f:
            f.write('{"event_type":"user_comment","timestamp":1,"details":{"text":"hi"}}\n')
        # Also create a rotated gz archive
        self._gz = self._logfile + ".20260101_000000.gz"
        with gzip.open(self._gz, "wt", encoding="utf-8") as fh:
            fh.write('{"event_type":"user_comment","timestamp":0,"details":{"text":"old"}}\n')
        # Inject a fresh ConversationLog pointing at our temp file
        reset_conversation_log()
        self._log_obj = ConversationLog(self._logfile)
        self._cl_mod = sys.modules.get("conversation_log")

    def tearDown(self):
        import shutil
        from conversation_log import reset_conversation_log
        shutil.rmtree(self._tmp, ignore_errors=True)
        reset_conversation_log()

    def _run_clear(self):
        with mock.patch("builtins.input", return_value="y"), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log_obj):
            manage_satin.cmd_log_clear(log_path=self._logfile)

    def test_clear_truncates_live_log(self):
        self._run_clear()
        self.assertEqual(os.path.getsize(self._logfile), 0)

    def test_clear_deletes_gz_archives(self):
        self._run_clear()
        self.assertFalse(os.path.exists(self._gz),
                         ".gz archive must be deleted by log clear")

    def test_cancel_does_not_clear(self):
        with mock.patch("builtins.input", return_value="n"), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log_obj):
            manage_satin.cmd_log_clear(log_path=self._logfile)
        self.assertGreater(os.path.getsize(self._logfile), 0)
        self.assertTrue(os.path.exists(self._gz))

    def test_closed_stdin_does_not_crash_or_clear(self):
        """Regression: EOFError from input() (closed stdin) must be treated
        as cancel, not propagate as an unhandled traceback."""
        with mock.patch("builtins.input", side_effect=EOFError), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log_obj):
            manage_satin.cmd_log_clear(log_path=self._logfile)  # must not raise
        self.assertGreater(os.path.getsize(self._logfile), 0)
        self.assertTrue(os.path.exists(self._gz))

    def test_missing_log_prints_message(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        missing = os.path.join(self._tmp, "nope.jsonl")
        with redirect_stdout(buf), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log_obj):
            manage_satin.cmd_log_clear(log_path=missing)
        self.assertIn("存在しません", buf.getvalue())


class LogSearchTests(unittest.TestCase):
    """cmd_log_search must search through live log (and archives) and display matches."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._logfile = os.path.join(self._tmp, "test.jsonl")
        import sys
        sys.path.insert(0, _MAIN)
        import conversation_log
        conversation_log.reset_conversation_log()
        from conversation_log import ConversationLog
        self._log = ConversationLog(self._logfile)
        self._log.log_user_comment("今日はいい天気ですね")
        self._log.log_user_comment("音楽が好きです")
        self._log.log_user_comment("ゲームを遊んでいます")

    def tearDown(self):
        import shutil, conversation_log
        shutil.rmtree(self._tmp, ignore_errors=True)
        conversation_log.reset_conversation_log()

    def _run_search(self, query, limit=0):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log):
            manage_satin.cmd_log_search(query, limit)
        return buf.getvalue()

    def test_search_finds_matching_entry(self):
        out = self._run_search("音楽")
        self.assertIn("音楽", out)
        self.assertNotIn("天気", out)

    def test_search_no_match_shows_message(self):
        out = self._run_search("存在しないキーワード123")
        self.assertIn("見つかりませんでした", out)

    def test_search_empty_query_returns_all(self):
        out = self._run_search("")
        self.assertIn("天気", out)
        self.assertIn("音楽", out)
        self.assertIn("ゲーム", out)

    def test_search_shows_timestamp_and_prefix(self):
        out = self._run_search("天気")
        # Should contain timestamp-format prefix [YYYY-MM-DD HH:MM:SS]
        self.assertRegex(out, r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\]")

    def test_search_limit_restricts_results(self):
        out = self._run_search("", limit=1)
        # With limit=1, only 1 entry should be shown
        lines = [l for l in out.strip().splitlines() if l.startswith("[")]
        self.assertEqual(len(lines), 1)

    def test_search_main_dispatch(self):
        """manage_satin.main() routes 'log search <query>' to cmd_log_search."""
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf), \
             mock.patch("conversation_log.get_conversation_log",
                        return_value=self._log):
            manage_satin.main(["log", "search", "音楽"])
        self.assertIn("音楽", buf.getvalue())


class DataPurgeTests(unittest.TestCase):
    """cmd_data_purge deletes all personal-data files; honours dry-run and confirmation."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        # Create three fake personal-data files
        self._files = []
        for name in ("conv.jsonl", "mood.json", "mood_history.jsonl"):
            p = os.path.join(self._tmp, name)
            with open(p, "w", encoding="utf-8") as f:
                f.write("data\n")
            self._files.append(p)
        self._items = [
            ("会話ログ", self._files[0]),
            ("好感度の状態", self._files[1]),
            ("好感度の履歴", self._files[2]),
        ]

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _run(self, *, inp=None, **kwargs):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        ctx = mock.patch.object(manage_satin, "_personal_data_paths",
                                return_value=self._items)
        with ctx, redirect_stdout(buf):
            if inp is not None:
                with mock.patch("builtins.input", return_value=inp):
                    manage_satin.cmd_data_purge(**kwargs)
            else:
                manage_satin.cmd_data_purge(**kwargs)
        return buf.getvalue()

    def test_dry_run_does_not_delete(self):
        out = self._run(dry_run=True)
        self.assertIn("dry-run", out)
        for p in self._files:
            self.assertTrue(os.path.exists(p))

    def test_confirmed_purge_deletes_all(self):
        out = self._run(inp="y")
        for p in self._files:
            self.assertFalse(os.path.exists(p))
        self.assertIn("削除しました", out)

    def test_cancel_keeps_files(self):
        self._run(inp="n")
        for p in self._files:
            self.assertTrue(os.path.exists(p))

    def test_closed_stdin_does_not_crash_or_delete(self):
        """Regression: EOFError from input() (closed stdin) must be treated
        as cancel, not propagate as an unhandled traceback — especially
        important for this specific command, whose whole point is
        irreversible deletion."""
        ctx = mock.patch.object(manage_satin, "_personal_data_paths",
                                return_value=self._items)
        with ctx, mock.patch("builtins.input", side_effect=EOFError):
            manage_satin.cmd_data_purge()  # must not raise
        for p in self._files:
            self.assertTrue(os.path.exists(p))

    def test_assume_yes_skips_confirmation(self):
        # No input() patched; --yes must not prompt
        out = self._run(assume_yes=True)
        for p in self._files:
            self.assertFalse(os.path.exists(p))
        self.assertIn("削除しました", out)

    def test_nothing_to_delete(self):
        for p in self._files:
            os.remove(p)
        out = self._run(assume_yes=True)
        self.assertIn("ありません", out)

    def test_main_dispatch_dry_run(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with mock.patch.object(manage_satin, "_personal_data_paths",
                               return_value=self._items), redirect_stdout(buf):
            rc = manage_satin.main(["data", "purge", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("dry-run", buf.getvalue())
        for p in self._files:
            self.assertTrue(os.path.exists(p))


class DataExportTests(unittest.TestCase):
    """data export carries every file data purge would erase, in a zip that
    backup restore puts back byte-for-byte (move to a new version/machine)."""

    def setUp(self):
        import shutil
        self._root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self._root, True)
        self._contents = {
            "avatar_event_log.jsonl": b'{"event":"user_comment","text":"hi"}\n',
            "avatar_event_log.jsonl.20260101_000000.gz": b"\x1f\x8bold",
            "config/mood.json": b'{"affinity": 77.5}',
            "config/mood_history.jsonl": b'{"date":"2026-11-19"}\n',
            "config/user_profile.json": "{\"name\": \"太郎\"}".encode("utf-8"),
            "config/avatar_history.json": b'["a.vrm"]',
            "config/avatar_history.fallback.json": b'["b.vrm"]',
            "avatar_history.fallback.json": b'["c.vrm"]',
        }
        self._items = []
        for rel, data in self._contents.items():
            p = os.path.join(self._root, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.write(data)
            self._items.append((rel, p))
        self._zip = os.path.join(self._root, "satin-memory.zip")
        patches = [
            mock.patch.object(manage_satin, "_ROOT", self._root),
            mock.patch.object(manage_satin, "_personal_data_paths",
                              return_value=self._items),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _quiet(self, fn, *a, **kw):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            fn(*a, **kw)
        return buf.getvalue()

    def test_export_contains_every_purge_target(self):
        import zipfile
        self._quiet(manage_satin.cmd_data_export, self._zip)
        with zipfile.ZipFile(self._zip) as zf:
            self.assertEqual(sorted(zf.namelist()), sorted(self._contents))

    def test_export_purge_restore_roundtrip_is_byte_identical(self):
        self._quiet(manage_satin.main, ["data", "export", self._zip])
        self._quiet(manage_satin.cmd_data_purge, assume_yes=True)
        for _rel, p in self._items:
            self.assertFalse(os.path.exists(p))
        with mock.patch("builtins.input", return_value="y"):
            self._quiet(manage_satin.cmd_backup_restore, self._zip, None)
        for rel, data in self._contents.items():
            with open(os.path.join(self._root, *rel.split("/")), "rb") as f:
                self.assertEqual(f.read(), data, rel)

    @unittest.skipIf(os.name == "nt", "POSIX permissions only")
    def test_export_zip_is_owner_only(self):
        import stat
        self._quiet(manage_satin.cmd_data_export, self._zip)
        self.assertEqual(stat.S_IMODE(os.stat(self._zip).st_mode), 0o600)

    def test_nothing_to_export_writes_no_file(self):
        for _rel, p in self._items:
            os.remove(p)
        out = self._quiet(manage_satin.cmd_data_export, self._zip)
        self.assertIn("ありません", out)
        self.assertFalse(os.path.exists(self._zip))

    def test_failed_export_preserves_preexisting_destination_zip(self):
        """A mid-export failure must not truncate a good backup at the same path."""
        import zipfile
        with open(self._zip, "wb") as f:
            f.write(b"PREVIOUS-GOOD-BACKUP")
        real_write = zipfile.ZipFile.write
        seen = []

        def flaky_write(zf, filename, arcname=None, *args, **kwargs):
            seen.append(arcname)
            if len(seen) == 2:
                raise OSError("simulated disk failure")
            return real_write(zf, filename, arcname, *args, **kwargs)

        with mock.patch.object(zipfile.ZipFile, "write", flaky_write), \
                self.assertRaises(SystemExit):
            self._quiet(manage_satin.cmd_data_export, self._zip)
        with open(self._zip, "rb") as f:
            self.assertEqual(f.read(), b"PREVIOUS-GOOD-BACKUP")

    def test_file_outside_root_is_excluded(self):
        import zipfile
        outside = tempfile.NamedTemporaryFile(delete=False)
        outside.close()
        self.addCleanup(os.remove, outside.name)
        self._items.append(("外部", outside.name))
        out = self._quiet(manage_satin.cmd_data_export, self._zip)
        self.assertIn("除外", out)
        with zipfile.ZipFile(self._zip) as zf:
            self.assertEqual(sorted(zf.namelist()), sorted(self._contents))


class PersonalDataPathsTests(unittest.TestCase):
    """_personal_data_paths enumerates conversation log, mood state, and mood history."""

    def test_includes_expected_categories(self):
        items = manage_satin._personal_data_paths()
        descs = [d for d, _ in items]
        self.assertTrue(any("会話ログ" in d for d in descs))
        self.assertTrue(any("好感度の状態" in d for d in descs))
        self.assertTrue(any("好感度の履歴" in d for d in descs))
        self.assertTrue(any("ユーザープロファイル" in d for d in descs))

    def test_includes_avatar_history(self):
        # data purge must also clear the avatar selection history, matching the
        # GUI's /forget-all (else CLI erasure leaves that trace behind).
        items = manage_satin._personal_data_paths()
        descs = [d for d, _ in items]
        self.assertTrue(any("アバター選択履歴" in d for d in descs))
        self.assertTrue(any("アバター選択履歴(退避)" in d for d in descs))
        self.assertTrue(any("アバター選択履歴(最終退避)" in d for d in descs))

    def test_includes_exact_last_resort_avatar_history_path(self):
        import avatar_model_store
        items = manage_satin._personal_data_paths()
        self.assertIn(
            (
                "アバター選択履歴(最終退避)",
                avatar_model_store.last_resort_fallback_history_path(),
            ),
            items,
        )

    def test_last_resort_avatar_history_is_exported_then_purged(self):
        import io
        import zipfile
        from contextlib import redirect_stdout
        import avatar_model_store
        import conversation_log
        import mood
        import user_profile

        with tempfile.TemporaryDirectory() as root:
            config_dir = os.path.join(root, "config")
            os.makedirs(config_dir)
            last_resort = os.path.join(root, "avatar_history.fallback.json")
            with open(last_resort, "w", encoding="utf-8") as f:
                json.dump(["/last-resort.vrm"], f)
            zip_path = os.path.join(root, "memory.zip")
            patches = [
                mock.patch.object(manage_satin, "_ROOT", root),
                mock.patch.object(
                    conversation_log, "DEFAULT_LOGFILE",
                    os.path.join(root, "avatar_event_log.jsonl"),
                ),
                mock.patch.object(
                    mood, "_default_mood_path", lambda: os.path.join(config_dir, "mood.json")
                ),
                mock.patch.object(
                    mood, "_default_mood_history_path",
                    lambda: os.path.join(config_dir, "mood_history.jsonl"),
                ),
                mock.patch.object(
                    user_profile, "_default_profile_path",
                    lambda: os.path.join(config_dir, "user_profile.json"),
                ),
                mock.patch.object(
                    avatar_model_store, "history_path",
                    lambda: os.path.join(config_dir, "avatar_history.json"),
                ),
                mock.patch.object(
                    avatar_model_store, "fallback_history_path",
                    lambda: os.path.join(config_dir, "avatar_history.fallback.json"),
                ),
                mock.patch.object(
                    avatar_model_store, "last_resort_fallback_history_path",
                    lambda: last_resort,
                ),
            ]
            for patcher in patches:
                patcher.start()
            try:
                with redirect_stdout(io.StringIO()):
                    manage_satin.cmd_data_export(zip_path)
                with zipfile.ZipFile(zip_path) as zf:
                    self.assertEqual(zf.namelist(), ["avatar_history.fallback.json"])

                with redirect_stdout(io.StringIO()):
                    manage_satin.cmd_data_purge(assume_yes=True)
                self.assertFalse(os.path.exists(last_resort))

                with mock.patch("builtins.input", return_value="y"), \
                     redirect_stdout(io.StringIO()):
                    manage_satin.cmd_backup_restore(zip_path, None)
                with open(last_resort, encoding="utf-8") as f:
                    self.assertEqual(json.load(f), ["/last-resort.vrm"])
            finally:
                for patcher in reversed(patches):
                    patcher.stop()


# --------------------------------------------------------------------------- #
# _mood_level_arrow — regression for alphabetic comparison bug
# --------------------------------------------------------------------------- #
class MoodLevelArrowTests(unittest.TestCase):
    """Regression: the old code used ``prev < curr`` (string comparison).
    Alphabetically: close < distant < friendly < neutral < reserved.
    Actual affinity order: distant < reserved < neutral < friendly < close.
    So 'neutral' → 'friendly' (improvement) gave ↓ instead of ↑.
    """

    def _arrow(self, prev, curr):
        return manage_satin._mood_level_arrow(prev, curr)

    # --- improvements (should be ↑) ---
    def test_distant_to_reserved_is_up(self):
        self.assertEqual(self._arrow("distant", "reserved"), "↑")

    def test_reserved_to_neutral_is_up(self):
        # Regression: "reserved" > "neutral" lexicographically → old code gave ↓
        self.assertEqual(self._arrow("reserved", "neutral"), "↑")

    def test_neutral_to_friendly_is_up(self):
        # Regression: "neutral" > "friendly" lexicographically → old code gave ↓
        self.assertEqual(self._arrow("neutral", "friendly"), "↑")

    def test_friendly_to_close_is_up(self):
        # Regression: "friendly" > "close" lexicographically → old code gave ↓
        self.assertEqual(self._arrow("friendly", "close"), "↑")

    # --- declines (should be ↓) ---
    def test_close_to_friendly_is_down(self):
        self.assertEqual(self._arrow("close", "friendly"), "↓")

    def test_friendly_to_neutral_is_down(self):
        self.assertEqual(self._arrow("friendly", "neutral"), "↓")

    def test_neutral_to_reserved_is_down(self):
        self.assertEqual(self._arrow("neutral", "reserved"), "↓")

    def test_reserved_to_distant_is_down(self):
        self.assertEqual(self._arrow("reserved", "distant"), "↓")

    # --- equal / unknown ---
    def test_same_level_is_down(self):
        self.assertEqual(self._arrow("neutral", "neutral"), "↓")

    def test_unknown_level_returns_down(self):
        self.assertEqual(self._arrow("unknown", "friendly"), "↓")
        self.assertEqual(self._arrow("neutral", ""), "↓")


class MoodShowTransitionArrowTests(unittest.TestCase):
    """cmd_mood_show must display ↑ for transitions that improve affinity."""

    def _run_show_with_transitions(self, transitions):
        import mood as _mood
        _mood.reset_mood_tracker()
        try:
            out = []
            with mock.patch("mood.load_level_transitions", return_value=transitions), \
                 mock.patch("mood._default_mood_history_path", return_value=""), \
                 mock.patch("mood._default_mood_path", return_value=""), \
                 mock.patch("builtins.print",
                            side_effect=lambda *a, **k: out.append(" ".join(str(x) for x in a))):
                manage_satin.cmd_mood_show()
        finally:
            _mood.reset_mood_tracker()
        return "\n".join(out)

    def test_neutral_to_friendly_shows_up_arrow(self):
        transitions = [{"date": "2026-01-01", "prev_level": "neutral", "level": "friendly"}]
        output = self._run_show_with_transitions(transitions)
        self.assertIn("↑", output)
        self.assertNotIn("↓", output.split("節目")[1] if "節目" in output else output)

    def test_friendly_to_close_shows_up_arrow(self):
        transitions = [{"date": "2026-01-02", "prev_level": "friendly", "level": "close"}]
        output = self._run_show_with_transitions(transitions)
        self.assertIn("↑", output)

    def test_close_to_friendly_shows_down_arrow(self):
        transitions = [{"date": "2026-01-03", "prev_level": "close", "level": "friendly"}]
        output = self._run_show_with_transitions(transitions)
        self.assertIn("↓", output)


if __name__ == "__main__":
    unittest.main()
