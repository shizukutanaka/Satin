"""
Regression tests for YouTubeVideo.from_dict input boundaries.

Non-str / non-datetime published_at values must be rejected at from_dict()
time with a reasoned ValueError, matching WebPage.from_dict, so cache restore
paths can evict and refetch instead of constructing a broken object that only
fails later in to_dict().
"""
import os
import sys
import unittest
from datetime import datetime

_MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main")
sys.path.insert(0, _MAIN)

from youtube_integrator import YouTubeVideo  # noqa: E402


class YouTubeVideoFromDictGuardTests(unittest.TestCase):
    BASE = {
        "video_id": "dQw4w9WgXcY",
        "title": "Test",
        "description": "desc",
        "channel_title": "Channel",
        "channel_id": "UC123",
        "duration": 3600,
        "view_count": 1000,
        "like_count": 100,
        "comment_count": 50,
        "tags": ["music", "pop"],
        "category_id": "10",
        "thumbnail_url": "https://example.com/thumb.jpg",
    }

    def _restore(self, **overrides):
        data = {**self.BASE, "published_at": "2024-01-15T10:30:00", **overrides}
        return YouTubeVideo.from_dict(data)

    def test_non_string_non_datetime_shapes_raise_reasoned_value_error(self):
        for bad in (123, 12.5, [1], {"a": 1}, True, None):
            with self.subTest(published_at=bad):
                with self.assertRaises(ValueError) as cm:
                    self._restore(published_at=bad)
                self.assertEqual(
                    str(cm.exception),
                    "published_at must be an ISO format string or datetime, "
                    f"got {type(bad).__name__}: {bad!r}",
                )

    def test_missing_published_at_raises_reasoned_value_error(self):
        data = dict(self.BASE)
        with self.assertRaises(ValueError) as cm:
            YouTubeVideo.from_dict(data)
        self.assertEqual(
            str(cm.exception),
            "published_at must be an ISO format string or datetime, "
            "got NoneType: None",
        )

    def test_datetime_instance_is_accepted_as_is(self):
        published_at = datetime(2024, 1, 15, 10, 30, 0)
        video = self._restore(published_at=published_at)
        self.assertIs(video.published_at, published_at)

    def test_valid_iso_string_round_trip_is_unchanged(self):
        video = self._restore(published_at="2024-01-15T10:30:00")
        self.assertEqual(video.published_at, datetime(2024, 1, 15, 10, 30, 0))
        restored = YouTubeVideo.from_dict(video.to_dict())
        self.assertEqual(restored.published_at, video.published_at)
        self.assertEqual(restored.video_id, video.video_id)

    def test_invalid_iso_string_still_raises_value_error(self):
        with self.assertRaises(ValueError):
            self._restore(published_at="not-an-iso-date")


if __name__ == "__main__":
    unittest.main()
