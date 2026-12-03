"""Keep upstream video metadata intact through the desktop preview and save paths."""

import base64
import json
import struct
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_webui_app as fixtures
from webui.desktop import Desktop


def _box(kind, payload):
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


# A small MP4-shaped fixture with a custom metadata box. The tests need no codec.
METADATA = _box(b"uuid", bytes.fromhex("be7acfcb97a942e89c71999491e3afac") + b"test AI origin metadata")
MARKED_VIDEO = _box(b"ftyp", b"isom\0\0\0\0") + _box(b"moov", _box(b"udta", METADATA))


class MediaProvenanceTests(unittest.TestCase):
    def setUp(self):
        fixtures.ApiTests.setUp(self)

    def test_comfy_video_keeps_metadata_in_the_response_and_recent_clip(self):
        job = str(uuid4())
        item = {"outputs": {"12": {"videos": [{"filename": "clip.mp4", "type": "output", "subfolder": "ai-assist"}]}}}
        with patch("app_core.photo_video.start", return_value=job):
            started = self.api.start_photo_video("photo", "Animate a toy.")
        self.assertEqual(started["job"], job)
        with patch("app_core.photo_video._request", side_effect=[json.dumps({job: item}).encode(), MARKED_VIDEO]):
            response = self.api.photo_video_status(job)
        self.assertTrue(response["ready"], response)
        self.assertEqual(base64.b64decode(response["video"]), MARKED_VIDEO)
        self.assertEqual((self.store.directory / "generated-clips" / f"{job}.mp4").read_bytes(), MARKED_VIDEO)
        self.assertEqual(base64.b64decode(self.api.load_recent_clip(job)["video"]), MARKED_VIDEO)

    def test_infinite_video_keeps_metadata_in_preview_and_export(self):
        clip = uuid4().hex
        folder = self.store.directory / "infinite" / clip
        folder.mkdir(parents=True)
        (folder / "clip.mp4").write_bytes(MARKED_VIDEO)
        target = self.store.directory / "export.mp4"
        self.api._desktop = Desktop(save_dialog=lambda _name: [str(target)])
        self.assertEqual(base64.b64decode(self.api.infinite_clip(clip)["video"]), MARKED_VIDEO)
        result = self.api.save_infinite_clip(clip)
        self.assertTrue(result["ok"], result)
        self.assertEqual(target.read_bytes(), MARKED_VIDEO)
