import tempfile
import unittest
from unittest.mock import patch
import app

SHORT = 'https://vt.tiktok.com/ZSGStVMQD/'
ID = '1234567890123456789'
CANONICAL = 'https://www.tiktok.com/@example/video/' + ID

class ShortIdentityTests(unittest.TestCase):
    def test_original_url_kept_with_canonical_identity(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'normalize', return_value=CANONICAL), patch.object(app, 'extract', return_value='video.mp4') as extract:
            self.assertEqual(app.fetch(SHORT, folder), 'video.mp4')
            extract.assert_called_once_with(SHORT, folder, expected_id=ID)

    def test_wrong_short_identity_rejected_before_download(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app.yt_dlp, 'YoutubeDL') as factory:
            y = factory.return_value.__enter__.return_value
            y.extract_info.return_value = {'id': '9999999999999999999'}
            with self.assertRaisesRegex(ValueError, 'media ID mismatch'):
                app.extract(SHORT, folder, expected_id=ID)
            y.process_info.assert_not_called()

    def test_unresolved_short_link_does_not_download(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'normalize', return_value=SHORT), patch.object(app, 'extract') as extract, patch.object(app, 'tiktok_public_page', side_effect=ValueError('unresolved')), patch.object(app, 'cobalt_extract') as cobalt:
            with self.assertRaisesRegex(ValueError, 'media ID could not be resolved'):
                app.fetch(SHORT, folder)
            extract.assert_not_called()
            cobalt.assert_not_called()

if __name__ == '__main__':
    unittest.main()
