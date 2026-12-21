"""
Tests for avatar_event_alert.py.

Covers: send_slack_alert graceful degradation when requests is None,
monitor_log deduplication by (timestamp, event_type), and alert
triggering only for known error event types.

Run: python -m unittest tests.test_avatar_event_alert -v
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
sys.path.insert(0, _MAIN)

import avatar_event_alert  # noqa: E402
from avatar_event_alert import send_slack_alert  # noqa: E402


class SendSlackAlertTests(unittest.TestCase):
    def test_requests_none_prints_and_returns(self):
        """When requests is unavailable, send_slack_alert must not raise."""
        with patch.object(avatar_event_alert, "requests", None):
            # Should not raise
            send_slack_alert("http://example.com/webhook", "hello")

    def test_posts_payload_on_success(self):
        mock_requests = MagicMock()
        mock_response = MagicMock()
        mock_requests.post.return_value = mock_response
        with patch.object(avatar_event_alert, "requests", mock_requests):
            send_slack_alert("http://hook", "test message")
        mock_requests.post.assert_called_once_with(
            "http://hook", json={"text": "test message"}, timeout=5
        )

    def test_exception_in_post_does_not_propagate(self):
        mock_requests = MagicMock()
        mock_requests.post.side_effect = ConnectionError("timeout")
        with patch.object(avatar_event_alert, "requests", mock_requests):
            send_slack_alert("http://hook", "msg")  # must not raise


class MonitorLogDeduplicationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._logfile = os.path.join(self._tmp, "events.log")

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _write_event(self, event_type, ts=1700000000.0, details=None):
        ev = {"timestamp": ts, "event_type": event_type, "details": details or {}}
        with open(self._logfile, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")

    def test_alert_sent_for_error_events(self):
        self._write_event("error", ts=1.0)
        alerts = []

        def fake_alert(url, msg):
            alerts.append(msg)

        # Run one iteration of monitor_log using a thread that we stop early
        with patch.object(avatar_event_alert, "send_slack_alert", fake_alert):
            stop = threading.Event()
            original_sleep = time.sleep

            def patched_sleep(_):
                stop.set()
                raise KeyboardInterrupt  # break the while True

            with patch("avatar_event_alert.time") as mock_time:
                mock_time.sleep.side_effect = patched_sleep
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook", poll_interval=0)
                except (KeyboardInterrupt, SystemExit):
                    pass

        self.assertEqual(len(alerts), 1)
        self.assertIn("error", alerts[0])

    def test_no_alert_for_info_event(self):
        self._write_event("info", ts=2.0)
        alerts = []

        def fake_alert(url, msg):
            alerts.append(msg)

        with patch.object(avatar_event_alert, "send_slack_alert", fake_alert):
            with patch("avatar_event_alert.time") as mock_time:
                mock_time.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook", poll_interval=0)
                except (KeyboardInterrupt, SystemExit):
                    pass

        self.assertEqual(alerts, [])

    def test_duplicate_events_not_re_alerted(self):
        """Same (timestamp, event_type) appearing twice should only trigger one alert."""
        self._write_event("disconnect", ts=3.0)
        self._write_event("disconnect", ts=3.0)
        alerts = []

        call_count = [0]

        def fake_alert(url, msg):
            alerts.append(msg)

        with patch.object(avatar_event_alert, "send_slack_alert", fake_alert):
            with patch("avatar_event_alert.time") as mock_time:
                mock_time.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook", poll_interval=0)
                except (KeyboardInterrupt, SystemExit):
                    pass

        self.assertEqual(len(alerts), 1)

    def test_undecodable_line_is_skipped_and_valid_error_rows_still_alert(self):
        with open(self._logfile, "wb") as f:
            f.write(b'{"timestamp":1.0,"event_type":"error","details":{"text":"before"}}\n')
            f.write(b'{"timestamp":2.0,"event_type":"error","details":{"text":"\xff"}}\n')
            f.write(b'{"timestamp":3.0,"event_type":"error","details":{"text":"after"}}\n')
        alerts = []

        def fake_alert(url, msg):
            alerts.append(msg)

        with patch.object(avatar_event_alert, "send_slack_alert", fake_alert):
            with patch("avatar_event_alert.time") as mock_time:
                mock_time.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook", poll_interval=0)
                except (KeyboardInterrupt, SystemExit):
                    pass

        self.assertEqual(len(alerts), 2)
        self.assertIn("before", alerts[0])
        self.assertIn("after", alerts[1])


class NonFiniteTimestampAlertTests(unittest.TestCase):
    """Regression: JSONL timestamps written as 1e999/NaN/Infinity are parsed
    by json.loads as inf/nan.  datetime.fromtimestamp() then raised inside the
    loop's broad outer handler after the event had already been marked seen,
    permanently dropping that error alert.  Non-finite timestamps must use the
    same epoch fallback as null timestamps and still send the alert."""

    def test_nonfinite_timestamp_error_event_still_alerts(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(tmp, ignore_errors=True))
        for bad in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(bad=bad):
                logfile = os.path.join(tmp, "events.log")
                with open(logfile, "w", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "timestamp": bad,
                        "event_type": "error",
                        "details": {"text": "boom"},
                    }) + "\n")
                alerts = []
                with patch.object(avatar_event_alert, "send_slack_alert",
                                  lambda _url, msg: alerts.append(msg)):
                    with patch("avatar_event_alert.time") as mock_time:
                        mock_time.sleep.side_effect = KeyboardInterrupt
                        try:
                            avatar_event_alert.monitor_log(logfile, "http://hook", poll_interval=0)
                        except (KeyboardInterrupt, SystemExit):
                            pass
                self.assertEqual(len(alerts), 1)
                self.assertIn("error", alerts[0])
                self.assertIn("boom", alerts[0])


    def test_nan_timestamp_is_deduplicated_across_polls(self):
        """Regression: NaN != NaN, so the (timestamp, event_type) dedup key
        never matched on the next poll and the same corrupt error row was
        re-alerted forever.  Non-finite timestamps must use a stable dedup key."""
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(tmp, ignore_errors=True))
        logfile = os.path.join(tmp, "events.log")
        with open(logfile, "w", encoding="utf-8") as f:
            f.write(json.dumps({
                "timestamp": float("nan"),
                "event_type": "error",
                "details": {"text": "boom"},
            }) + "\n")
        alerts = []
        with patch.object(avatar_event_alert, "send_slack_alert",
                          lambda _url, msg: alerts.append(msg)):
            with patch("avatar_event_alert.time") as mock_time:
                mock_time.sleep.side_effect = [None, KeyboardInterrupt]
                try:
                    avatar_event_alert.monitor_log(logfile, "http://hook", poll_interval=0)
                except (KeyboardInterrupt, SystemExit):
                    pass
        self.assertEqual(len(alerts), 1)


class MissingKeysRobustnessTest(unittest.TestCase):
    """Regression: bracket access on ev['event_type'] etc. raised KeyError for incomplete events."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self._logfile = os.path.join(self._tmp, "events.log")

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_null_timestamp_does_not_crash(self):
        """Regression: ev['timestamp'] == null caused fromtimestamp(None) TypeError."""
        with open(self._logfile, "w", encoding="utf-8") as f:
            f.write(json.dumps({"timestamp": None, "event_type": "error"}) + "\n")

        with patch.object(avatar_event_alert, "send_slack_alert", lambda *a: None):
            with patch("avatar_event_alert.time") as mt:
                mt.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook")
                except (KeyboardInterrupt, SystemExit):
                    pass  # must not raise TypeError

    def test_event_missing_type_does_not_crash(self):
        with open(self._logfile, "w", encoding="utf-8") as f:
            f.write(json.dumps({"timestamp": 1.0}) + "\n")  # no event_type

        with patch.object(avatar_event_alert, "send_slack_alert", lambda *a: None):
            with patch("avatar_event_alert.time") as mt:
                mt.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook")
                except (KeyboardInterrupt, SystemExit):
                    pass  # must not raise KeyError

    def test_event_missing_details_does_not_crash(self):
        with open(self._logfile, "w", encoding="utf-8") as f:
            f.write(json.dumps({"timestamp": 1.0, "event_type": "error"}) + "\n")  # no details

        alerts = []
        with patch.object(avatar_event_alert, "send_slack_alert", lambda url, msg: alerts.append(msg)):
            with patch("avatar_event_alert.time") as mt:
                mt.sleep.side_effect = KeyboardInterrupt
                try:
                    avatar_event_alert.monitor_log(self._logfile, "http://hook")
                except (KeyboardInterrupt, SystemExit):
                    pass
        self.assertEqual(len(alerts), 1)  # alert fires despite missing details


if __name__ == "__main__":
    unittest.main()
