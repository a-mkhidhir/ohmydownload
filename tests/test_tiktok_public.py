import ast
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse
from urllib.request import Request
from urllib.error import URLError

class PublicFallbackTests(unittest.TestCase):
    def test_canonical_network_failure_then_second_cdn(self):
        tree = ast.parse(Path('app.py').read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'tiktok_public_page')
        media_id = '7718620359808863508'
        path = '/embed/v2/' + media_id
        urls = ['https://a.tiktokcdn.com/a', 'https://b.tiktokcdn.com/b']
        data = {'source': {'data': {path: {'videoData': {'itemInfos': {'id': media_id, 'video': {'urls': urls}}}}}}}
        html = '<script id="__FRONTITY_CONNECT_STATE__">' + json.dumps(data) + '</script>'
        calls = []
        class Opener:
            def open(self, request, timeout):
                calls.append(request.full_url)
                if len(calls) in (1, 3):
                    raise URLError('mock network failure')
                return io.BytesIO(html.encode() if len(calls) == 2 else b'0000ftypmock')
        env = dict(os=os, re=re, json=json, urlparse=urlparse, URLRequest=Request, NoRedirect=lambda: None, build_opener=lambda _: Opener())
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app.py', 'exec'), env)
        with tempfile.TemporaryDirectory() as folder, patch('subprocess.run') as decode:
            result = env['tiktok_public_page']('https://www.tiktok.com/@test/video/' + media_id, folder)
            self.assertEqual(Path(result).read_bytes(), b'0000ftypmock')
            self.assertEqual(calls[2:], urls)
            decode.assert_called_once()

    def test_primary_rejects_wrong_canonical_id(self):
        tree = ast.parse(Path('app.py').read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'extract')
        from unittest.mock import MagicMock
        y = MagicMock()
        y.__enter__.return_value = y
        y.extract_info.return_value = {'id': '9999999999999999999'}
        env = dict(os=os, re=re, urlparse=urlparse, yt_dlp=MagicMock(YoutubeDL=MagicMock(return_value=y)))
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app.py', 'exec'), env)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, 'media ID mismatch'):
                env['extract']('https://www.tiktok.com/@test/video/7718620359808863508', folder)
        y.process_info.assert_not_called()

if __name__ == '__main__':
    unittest.main()
