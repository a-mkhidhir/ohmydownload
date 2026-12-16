import io
import json
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from app import tiktok_public_page

class CDNAccessTests(unittest.TestCase):
    def test_access_denial_stops_retries(self):
        media_id = "1234567890123456789"
        page = "https://www.tiktok.com/@test/video/" + media_id
        first = "https://a.tiktokcdn.com/first.mp4"
        second = "https://b.tiktokcdn.com/second.mp4"
        data = {"ItemModule": {media_id: {"id": media_id, "video": {"playAddr": [first, second]}}}}
        html = ('<script id="SIGI_STATE">' + json.dumps(data) + '</script>').encode()
        for status in (401, 403, 429):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder, patch("app.build_opener") as factory:
                opener = factory.return_value
                opener.open.side_effect = [io.BytesIO(html), HTTPError(first, status, "denied", {}, None)]
                with self.assertRaisesRegex(ValueError, "access restricted"):
                    tiktok_public_page(page, folder)
                self.assertEqual(opener.open.call_count, 2)
