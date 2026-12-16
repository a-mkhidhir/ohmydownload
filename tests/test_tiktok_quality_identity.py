import ast
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import urlparse

class QualityIdentityTests(unittest.TestCase):
    def test_rejects_wrong_or_unresolved_id_before_download(self):
        node=next(n for n in ast.parse(Path('app.py').read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='quality_options')
        for target in ('https://www.tiktok.com/@test/video/7718620359808863508','https://vt.tiktok.com/example/'):
            with self.subTest(target=target):
                client=MagicMock()
                client.__enter__.return_value=client
                client.extract_info.return_value={'id':'7718620359808863509'}
                env=dict(re=re,urlparse=urlparse,normalize=lambda _:target,yt_dlp=SimpleNamespace(YoutubeDL=lambda _:client))
                exec(compile(ast.Module(body=[node],type_ignores=[]),'app.py','exec'),env)
                with self.assertRaisesRegex(ValueError,'TikTok media ID'):
                    env['quality_options'](target,'/unused',720)
                client.process_info.assert_not_called()
                if 'vt.tiktok.com' in target:
                    client.extract_info.assert_not_called()
                else:
                    client.extract_info.assert_called_once_with(target,download=False)
