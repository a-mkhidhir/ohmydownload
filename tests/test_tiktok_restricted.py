import ast
import io
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request

class RestrictedTests(unittest.TestCase):
    def test_private_item_stops_before_embed(self):
        node = next(n for n in ast.parse(Path('app.py').read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'tiktok_public_page')
        media_id = '7718620359808863508'
        data = {'ItemModule': {media_id: {'id': media_id, 'privateItem': True}}}
        html = '<script id="SIGI_STATE">' + json.dumps(data) + '</script>'
        calls = []
        class Opener:
            def open(self, request, timeout):
                calls.append(request.full_url)
                return io.BytesIO(html.encode())
        env = dict(re=re, json=json, urlparse=urlparse, URLRequest=Request, NoRedirect=lambda: None, build_opener=lambda _: Opener())
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app.py', 'exec'), env)
        with self.assertRaisesRegex(ValueError, 'private media'):
            env['tiktok_public_page']('https://www.tiktok.com/@test/video/' + media_id, '.')
        self.assertEqual(len(calls), 1)
