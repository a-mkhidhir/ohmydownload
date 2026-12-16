import unittest
from unittest.mock import patch, MagicMock
import app

class OriginalQualityTests(unittest.TestCase):
    def test_original_short_url_used(self):
        url = 'https://vt.tiktok.com/ZSGStVMQD/'
        media_id = '1234567890123456789'
        canonical = 'https://www.tiktok.com/@example/video/' + media_id
        with patch.object(app, 'normalize', return_value=canonical), patch.object(app.yt_dlp, 'YoutubeDL') as factory:
            y = factory.return_value.__enter__.return_value
            y.extract_info.return_value = {'id': media_id, 'formats': []}
            self.assertEqual(app.quality_options(url)['qualities'], [])
            y.extract_info.assert_called_once_with(url, download=False)

    def test_wrong_id_never_downloaded(self):
        url = 'https://vm.tiktok.com/example/'
        canonical = 'https://www.tiktok.com/@example/video/1234567890123456789'
        with patch.object(app, 'normalize', return_value=canonical), patch.object(app.yt_dlp, 'YoutubeDL') as factory:
            y = factory.return_value.__enter__.return_value
            y.extract_info.return_value = {'id': '9999999999999999999'}
            with self.assertRaisesRegex(ValueError, 'media ID mismatch'):
                app.quality_options(url, '/unused', 720)
            y.process_info.assert_not_called()

if __name__ == '__main__':
    unittest.main()
