import os,tempfile,shutil,asyncio
from urllib.parse import urlparse, parse_qs, urljoin, quote
from urllib.request import Request as URLRequest, build_opener, HTTPRedirectHandler
import re,json
from fastapi import FastAPI,HTTPException
from fastapi.responses import HTMLResponse,FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel
import yt_dlp
app=FastAPI()
slots=asyncio.Semaphore(3)
class Request(BaseModel):
    url:str
    quality:int|None=None
@app.get('/',response_class=HTMLResponse)
def home():
    return open('index.html').read()
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
def normalize_other(url):
    groups=[{'facebook.com','www.facebook.com','m.facebook.com','fb.watch'},{'tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'},{'threads.net','www.threads.net','threads.com','www.threads.com'}]
    p=urlparse(url)
    hosts=next((g for g in groups if p.hostname in g),set())
    opener=build_opener(NoRedirect())
    from urllib.error import HTTPError
    for _ in range(6):
        p=urlparse(url)
        if p.scheme!='https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443):
            raise ValueError('Invalid platform redirect')
        if not (p.path.startswith('/share/') or p.hostname in ('fb.watch','vm.tiktok.com','vt.tiktok.com') or p.path.startswith('/t/')):
            return url
        try:
            with opener.open(URLRequest(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=10):
                return url
        except HTTPError as e:
            if e.code not in (301,302,303,307,308) or not e.headers.get('Location'):
                return url
            url=urljoin(url,e.headers['Location'])
    raise ValueError('Too many redirects')
def normalize(url):
    p=urlparse(url)
    if p.hostname not in ('instagram.com','www.instagram.com'):
        return normalize_other(url)
    opener=build_opener(NoRedirect())
    for _ in range(5):
        p=urlparse(url)
        if p.scheme!='https' or p.hostname not in ('instagram.com','www.instagram.com') or p.username or p.password or p.port not in (None,443):
            raise ValueError('Invalid Instagram redirect')
        m=re.fullmatch(r'/(reel|reels|p|tv)/([A-Za-z0-9_-]+)/?',p.path)
        if m:
            return 'https://www.instagram.com/'+('reel' if m[1]=='reels' else m[1])+'/'+m[2]+'/'
        story_match=re.fullmatch(r'/stories/([A-Za-z0-9_.]+)/([0-9]+)/?',p.path)
        if story_match:
            return 'https://www.instagram.com/stories/'+story_match[1]+'/'+story_match[2]+'/'
        if p.path.startswith('/accounts/login'):
            raise ValueError('Login required')
        if not p.path.startswith('/share/'):
            raise ValueError('Unsupported Instagram link')
        from urllib.error import HTTPError
        try:
            with opener.open(URLRequest(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=10) as response:
                raise ValueError('Share link did not redirect')
        except HTTPError as e:
            if e.code not in (301,302,303,307,308) or not e.headers.get('Location'):
                raise
            url=urljoin(url,e.headers['Location'])
    raise ValueError('Too many redirects')
def public_html_extract(url,folder):
    from html.parser import HTMLParser
    class Metadata(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='meta' and a.get('property') in ('og:video','og:video:url','og:video:secure_url'):
                self.urls.append(a.get('content',''))
    opener=build_opener(NoRedirect())
    with opener.open(URLRequest(url,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html'}),timeout=15) as response:
        parser=Metadata()
        import json
        html=response.read(4*1024*1024).decode('utf-8','replace')
        parser.feed(html)
        for match in re.finditer(r'"(?:playable_url|playable_url_quality_hd|browser_native_hd_url|browser_native_sd_url|video_url)"\s*:\s*("(?:[^"\\]|\\.)*")',html):
            try:
                parser.urls.append(json.loads(match.group(1)))
            except ValueError:
                continue
            if len(parser.urls)>=30:
                break
    for target in dict.fromkeys(parser.urls[:30]):
        p=urlparse(target)
        h=p.hostname or ''
        if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or not (h.endswith('.fbcdn.net') or h.endswith('.cdninstagram.com')):
            continue
        path=os.path.join(folder,'public.mp4')
        with opener.open(URLRequest(target),timeout=30) as response:
            if not response.headers.get('Content-Type','').startswith('video/'):
                continue
            with open(path,'wb') as out:
                total=0
                while True:
                    chunk=response.read(65536)
                    if not chunk: break
                    total+=len(chunk)
                    if total>500*1024*1024: raise ValueError('Too large')
                    out.write(chunk)
        with open(path,'rb') as f:
            if b'ftyp' in f.read(64): return path
        os.unlink(path)
    raise ValueError('No public MP4 metadata found')

from threading import Lock
threads_slot=Lock()

# MIT License
# 
# Copyright (c) 2026 Trishiraj
# 
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
# 
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
# 
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
# 
# Adapted from StarkDroid/threads-dl v1.7.0
def walk(node):
    """Yield every dict nested in a JSON value."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def load_ssr_blocks(html_text: str) -> list:
    blocks = re.findall(
        r'<script type="application/json"[^>]*>(.*?)</script>', html_text, re.S
    )
    parsed = []
    for raw in blocks:
        try:
            parsed.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return parsed



def threads_ssr(url,folder):
    import json, subprocess, time
    from urllib.error import HTTPError
    p=urlparse(url)
    hosts=('threads.com','www.threads.com','threads.net','www.threads.net')
    opener=build_opener(NoRedirect())
    headers={'User-Agent':'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1','Accept':'text/html,application/xhtml+xml','Sec-Fetch-Mode':'navigate','Sec-Fetch-Site':'none','Sec-Fetch-Dest':'document','Sec-Fetch-User':'?1'}
    for _ in range(5):
        p=urlparse(url)
        if p.scheme!='https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443): raise ValueError('Invalid Threads redirect')
        if 'login' in p.path: raise ValueError('THREADS_ACCESS_RESTRICTED')
        if parse_qs(p.query).get('error')==['invalid_post']: raise ValueError('THREADS_INVALID_POST')
        try:
            with opener.open(URLRequest(url,headers=headers),timeout=12) as response:
                html=response.read(8*1024*1024+1)
            break
        except HTTPError as e:
            if e.code in (401,403,429): raise ValueError('THREADS_ACCESS_RESTRICTED') from None
            if e.code not in (301,302,303,307,308) or not e.headers.get('Location'): raise
            url=urljoin(url,e.headers['Location'])
    else: raise ValueError('Too many redirects')
    if len(html)>8*1024*1024: raise ValueError('THREADS_HTML_TOO_LARGE')
    from html.parser import HTMLParser
    class Canonical(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='meta' and a.get('property')=='og:url': self.urls.append(a.get('content',''))
            if tag=='link' and a.get('rel')=='canonical': self.urls.append(a.get('href',''))
    parser=Canonical()
    parser.feed(html.decode('utf-8','replace'))
    m=re.fullmatch(r'/@[^/]+/post/([A-Za-z0-9_-]+)/?',urlparse(url).path)
    if not m:
        for candidate in parser.urls[:10]:
            p=urlparse(urljoin(url,candidate))
            if p.scheme!='https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443): continue
            m=re.fullmatch(r'/@[^/]+/post/([A-Za-z0-9_-]+)/?',p.path)
            if m: break
    if not m: raise ValueError('THREADS_SHARE_UNRESOLVED')
    targets=[]
    for block in load_ssr_blocks(html.decode('utf-8','replace')):
        for node in walk(block):
            if (node.get('code') or node.get('shortcode'))!=m[1]: continue
            for item in (node.get('carousel_media') or [node]):
                if not isinstance(item,dict): continue
                for v in (item.get('video_versions') or []):
                    if isinstance(v,dict) and isinstance(v.get('url'),str): targets.append(v['url'])
    print('Threads SSR candidates:',len(targets),flush=True)
    deadline=time.monotonic()+45
    for target in list(dict.fromkeys(targets))[:5]:
        p=urlparse(target)
        if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or not (p.hostname or '').endswith(('.fbcdn.net','.cdninstagram.com')): continue
        path=os.path.join(folder,'threads_ssr.mp4')
        try:
            with opener.open(URLRequest(target),timeout=10) as response,open(path,'wb') as out:
                if not response.headers.get('Content-Type','').startswith('video/'): continue
                total=0
                while True:
                    if time.monotonic()>deadline: raise TimeoutError()
                    chunk=response.read(65536)
                    if not chunk: break
                    total+=len(chunk)
                    if total>500*1024*1024: raise ValueError('Too large')
                    out.write(chunk)
            probe=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=codec_name','-of','csv=p=0',path],capture_output=True,timeout=8)
            if probe.returncode==0 and probe.stdout.strip()==b'h264': return path
        except (OSError,subprocess.SubprocessError): pass
        if os.path.exists(path): os.unlink(path)
    raise ValueError('THREADS_SSR_NO_PLAYABLE_MP4')

def threads_browser(url,folder):
    import subprocess,time
    from playwright.sync_api import sync_playwright
    hosts=('threads.com','www.threads.com','threads.net','www.threads.net')
    def allowed(value,media=False):
        p=urlparse(value)
        return p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and (p.hostname in hosts or (media and (p.hostname or '').endswith(('.fbcdn.net','.cdninstagram.com'))))
    if not allowed(url): raise ValueError('THREADS_INVALID_POST')
    if not threads_slot.acquire(blocking=False): raise ValueError('THREADS_BROWSER_BUSY')
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                context=browser.new_context(accept_downloads=False,service_workers='block')
                page=context.new_page()
                observed=[]
                def route_request(route):
                    req=route.request
                    if allowed(req.url,not req.is_navigation_request()) and req.resource_type not in ('font','image'):
                        route.continue_()
                    else: route.abort()
                context.route('**/*',route_request)
                def response_seen(response):
                    if len(observed)<20 and allowed(response.url,True) and response.status in (200,206) and response.headers.get('content-type','').startswith('video/mp4'):
                        observed.append(response.url)
                page.on('response',response_seen)
                response=page.goto(url,wait_until='domcontentloaded',timeout=20000)
                if response is None or response.status in (401,403,429): raise ValueError('THREADS_ACCESS_RESTRICTED')
                page.wait_for_timeout(3000)
                p=urlparse(page.url)
                if 'login' in p.path or page.locator('input[type=password]').count(): raise ValueError('THREADS_ACCESS_RESTRICTED')
                if response.status>=400 or parse_qs(p.query).get('error')==['invalid_post']: raise ValueError('THREADS_INVALID_POST')
                if not allowed(page.url) or not re.fullmatch(r'/@[^/]+/post/[A-Za-z0-9_-]+/?',p.path): raise ValueError('THREADS_SHARE_UNRESOLVED')
                videos=page.locator('video')
                if videos.count()!=1: raise ValueError('THREADS_NO_UNAMBIGUOUS_PUBLIC_VIDEO')
                target=videos.first.evaluate('(v) => v.currentSrc || v.src || ""')
                if target.startswith('blob:') and len(set(observed))==1: target=observed[0]
                if not allowed(target,True) or (urlparse(target).hostname or '') in hosts: raise ValueError('THREADS_NO_PUBLIC_MP4')
            finally:
                browser.close()
        path=os.path.join(folder,'threads_browser.mp4')
        deadline=time.monotonic()+45
        with build_opener(NoRedirect()).open(URLRequest(target),timeout=10) as response,open(path,'wb') as out:
            if not response.headers.get('Content-Type','').startswith('video/'): raise ValueError('THREADS_NO_PUBLIC_MP4')
            total=0
            while True:
                if time.monotonic()>deadline: raise TimeoutError('THREADS_DOWNLOAD_TIMEOUT')
                chunk=response.read(65536)
                if not chunk: break
                total+=len(chunk)
                if total>500*1024*1024: raise ValueError('Too large')
                out.write(chunk)
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',path,'-map','0:v:0','-t','5','-f','null','-'],check=True,timeout=20,capture_output=True)
        return path
    finally:
        threads_slot.release()

def tiktok_public_page(url,folder):
    # Independent public-page metadata fallback; no login or challenge bypass.
    import subprocess,time
    p=urlparse(url)
    match=re.search(r'/(?:video|photo|story)/(\d{15,25})(?:/|$)',p.path)
    if not match: raise ValueError('TikTok canonical media ID unavailable')
    media_id=match[1]
    opener=build_opener(NoRedirect())
    headers={'User-Agent':'Mozilla/5.0','Referer':'https://www.tiktok.com/'}
    from urllib.error import HTTPError, URLError
    try:
        with opener.open(URLRequest(url,headers=headers),timeout=15) as response:
            html=response.read(8*1024*1024).decode('utf-8','replace')
    except HTTPError as exc:
        if exc.code not in (404, 500, 502, 503, 504): raise
        html=''
    except (URLError, TimeoutError):
        html=''
    from html.parser import HTMLParser
    class Scripts(HTMLParser):
        active=False
        def __init__(self):
            super().__init__(); self.parts=[]
        def handle_starttag(self,tag,attrs):
            if tag=='script' and dict(attrs).get('id') in ('__UNIVERSAL_DATA_FOR_REHYDRATION__','SIGI_STATE'):
                self.active=True
        def handle_endtag(self,tag):
            if tag=='script': self.active=False
        def handle_data(self,data):
            if self.active: self.parts.append(data)
    parser=Scripts(); parser.feed(html)
    items=[]
    for raw in parser.parts:
        try: data=json.loads(raw)
        except ValueError: continue
        scope=data.get('__DEFAULT_SCOPE__',{})
        for key in ('webapp.video-detail','webapp.photo-detail','webapp.story-detail'):
            detail=scope.get(key) or {}
            if detail.get('statusCode',0)!=0:
                raise ValueError('TikTok public media unavailable; access restricted')
            items.append(detail.get('itemInfo',{}).get('itemStruct',{}))
        items.append(data.get('ItemModule',{}).get(media_id,{}))
    matching=[x for x in items if isinstance(x,dict) and str(x.get('id'))==media_id]
    if any(x.get('privateItem') or x.get('secret') for x in matching):
        raise ValueError('TikTok login required or private media')
    item=next(iter(matching),None)
    if not item:
        # Public embed metadata approach independently implemented from tt-dlp.
        embed_path='/embed/v2/'+media_id
        with opener.open(URLRequest('https://www.tiktok.com'+embed_path,headers=headers),timeout=15) as response:
            embed_html=response.read(8*1024*1024).decode('utf-8','replace')
        match=re.search(r'<script[^>]+id=["\x27]__FRONTITY_CONNECT_STATE__["\x27][^>]*>(.*?)</script>',embed_html,re.I|re.S)
        if not match: raise ValueError('TikTok public embed metadata unavailable')
        sources=json.loads(match[1]).get('source',{}).get('data',{})
        embed=sources.get(embed_path) or sources.get(embed_path+'/') or {}
        video_data=embed.get('videoData') or {}
        item=video_data.get('itemInfos') or {}
        if str(item.get('id'))!=media_id or item.get('privateItem') or item.get('secret'):
            raise ValueError('TikTok public embed item unavailable or ID mismatch')
        item=dict(item)
        if isinstance(video_data.get('imagePostInfo'),dict):
            item['imagePostInfo']=video_data['imagePostInfo']
    photo_candidates=[v for v in (item.get('imagePost'),item.get('imagePostInfo'),item.get('image_post_info')) if isinstance(v,dict)]
    photo=max(photo_candidates,key=lambda v: bool(v.get('images') or v.get('displayImages')),default=None)
    video=item.get('video') or {}
    def address_urls(value):
        if isinstance(value,str): return [value]
        if isinstance(value,dict): value=value.get('urlList') or value.get('UrlList') or value.get('urls') or []
        if isinstance(value,str): return [value]
        return [v for v in value if isinstance(v,str)] if isinstance(value,list) else []
    urls=[]
    for key in ('playAddr','downloadAddr','urls'):
        urls.extend(address_urls(video.get(key)))
    rates=video.get('bitrateInfo') or []
    if isinstance(rates,dict): rates=[rates]
    for rate in rates:
        if isinstance(rate,dict): urls.extend(address_urls(rate.get('PlayAddr') or rate.get('playAddr')))
    if photo is not None:
        images=photo.get('images') or photo.get('displayImages') or []
        direct=not bool(photo.get('images'))
        if not 1<=len(images)<=35:
            raise ValueError('TikTok slideshow image count unsupported')
        deadline=time.monotonic()+90
        frames=[]
        for index,image in enumerate(images):
            frame=os.path.join(folder,f'slide-{index:03d}.jpg')
            for target in address_urls(image if direct else (image.get('imageURL') or image.get('imageUrl') or image.get('displayImage')))[:3]:
                q=urlparse(target); h=q.hostname or ''
                if q.scheme!='https' or q.username or q.password or q.port not in (None,443) or not any(h.endswith('.'+d) for d in ('tiktokcdn.com','tiktokcdn-us.com','tiktokv.com','byteoversea.com')):
                    continue
                if time.monotonic()>=deadline: raise ValueError('TikTok slideshow timeout')
                try:
                    with opener.open(URLRequest(target,headers=headers),timeout=min(10,max(1,deadline-time.monotonic()))) as response:
                        data=response.read(8*1024*1024+1)
                    if len(data)>8*1024*1024: continue
                    source=os.path.join(folder,'slide-source')
                    with open(source,'wb') as out: out.write(data)
                    subprocess.run(['ffmpeg','-y','-v','error','-i',source,'-frames:v','1','-vf','scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1',frame],check=True,timeout=max(1,deadline-time.monotonic()),capture_output=True)
                    frames.append(frame)
                    break
                except HTTPError as exc:
                    if exc.code in (401,403,429): raise
                except (URLError,TimeoutError,subprocess.SubprocessError):
                    continue
            else:
                raise ValueError('TikTok slideshow image unavailable')
        manifest=os.path.join(folder,'slides.txt')
        with open(manifest,'w') as out:
            for frame in frames:
                out.write("file '"+os.path.basename(frame)+"'\nduration 3\n")
            out.write("file '"+os.path.basename(frames[-1])+"'\n")
        path=os.path.join(folder,'public-slideshow.mp4')
        subprocess.run(['ffmpeg','-y','-v','error','-f','concat','-safe','1','-i',manifest,'-c:v','libx264','-pix_fmt','yuv420p','-r','25','-movflags','+faststart',path],check=True,timeout=max(1,deadline-time.monotonic()),capture_output=True)
        if not 0<os.path.getsize(path)<=500*1024*1024: raise ValueError('TikTok slideshow output limit')
        return path
    if not urls: raise ValueError('TikTok public video URL unavailable')
    path=os.path.join(folder,'public-tiktok.mp4')
    deadline=time.monotonic()+90
    failures=[]
    for target in list(dict.fromkeys(urls))[:6]:
        if time.monotonic()>=deadline: break
        try:
            q=urlparse(target); h=q.hostname or ''
            if q.scheme!='https' or q.username or q.password or q.port not in (None,443) or not any(h.endswith('.'+d) for d in ('tiktokcdn.com','tiktokcdn-us.com','tiktokv.com','byteoversea.com')):
                raise ValueError('Unexpected TikTok media host')
            with opener.open(URLRequest(target,headers=headers),timeout=min(15,max(1,deadline-time.monotonic()))) as response,open(path,'wb') as out:
                total=0
                while True:
                    chunk=response.read(65536)
                    if not chunk: break
                    total+=len(chunk)
                    if total>500*1024*1024 or time.monotonic()>deadline: raise ValueError('TikTok download limit')
                    out.write(chunk)
            with open(path,'rb') as media:
                if b'ftyp' not in media.read(64): raise ValueError('Not MP4')
            subprocess.run(['ffmpeg','-v','error','-xerror','-i',path,'-map','0:v:0','-f','null','-'],check=True,timeout=max(1,deadline-time.monotonic()),capture_output=True)
            return path
        except Exception as exc:
            if os.path.exists(path): os.unlink(path)
            if isinstance(exc, HTTPError) and exc.code in (401, 403, 429):
                raise ValueError('TikTok CDN access restricted') from exc
            failures.append(type(exc).__name__)
    raise ValueError('TIKTOK_CDN_FAILED: '+','.join(failures or ['deadline']))

def fetch(url,folder):
    original_url=url
    if urlparse(url).hostname in ('threads.net','www.threads.net','threads.com','www.threads.com'):
        try:
            return threads_ssr(url,folder)
        except Exception as exc:
            print('Threads SSR:',type(exc).__name__,str(exc)[:100],flush=True)
            if 'ACCESS_RESTRICTED' in str(exc) or 'INVALID_POST' in str(exc): raise
            return threads_browser(url,folder)
    try:
        url=normalize(url)
    except Exception as exc:
        if 'login required' in str(exc).lower():
            raise
    if urlparse(url).hostname in ('threads.net','www.threads.net','threads.com','www.threads.com') and parse_qs(urlparse(url).query).get('error') == ['invalid_post']:
        raise ValueError('THREADS_INVALID_POST')
    if urlparse(url).hostname in ('threads.net','www.threads.net','threads.com','www.threads.com'):
        try:
            return public_html_extract(url,folder)
        except Exception:
            return threads_browser(url,folder)
    candidates=[url]
    p=urlparse(url)
    if p.hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com') and original_url != url:
        candidates.insert(0,original_url)
    if p.hostname in ('facebook.com','www.facebook.com','m.facebook.com'):
        match=re.fullmatch(r'/reel/([0-9]+)/?',p.path)
        if match:
            candidates.extend(['https://www.facebook.com/watch/?v='+match[1], 'https://www.facebook.com/video.php?v='+match[1], 'https://www.facebook.com/plugins/video.php?href='+quote('https://www.facebook.com/reel/'+match[1],safe='')])
    last=None
    if p.hostname in ('facebook.com','www.facebook.com','m.facebook.com','fb.watch','threads.net','www.threads.net','threads.com','www.threads.com'):
        try:
            return public_html_extract(url,folder)
        except Exception as exc:
            print('Public HTML extraction failed:',type(exc).__name__,str(exc)[:160],flush=True)
            for f in os.listdir(folder):
                os.unlink(os.path.join(folder,f))
    for candidate in candidates:
        try:
            if p.hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
                expected=re.search(r'/(?:video|photo|story)/(\d{15,25})(?:/|$)',p.path)
                if not expected:
                    raise ValueError('TikTok media ID could not be resolved')
                return extract(candidate,folder,expected_id=expected[1])
            return extract(candidate,folder)
        except Exception as exc:
            last=exc
            if any(marker in str(exc).lower() for marker in ('only available for registered users','login required','private video','private media','access restricted','http error 401','http error 403','http error 429')):
                raise
            for f in os.listdir(folder):
                os.unlink(os.path.join(folder,f))
    if p.hostname in ('facebook.com','www.facebook.com','m.facebook.com','fb.watch','threads.net','www.threads.net','threads.com','www.threads.com'):
        try:
            return cobalt_extract(url,folder)
        except Exception as exc:
            print('Cobalt fallback failed:',type(exc).__name__,str(exc)[:300],flush=True)
            raise ValueError('COBALT_UPSTREAM_FAILED: '+str(exc)[:160]) from None
    if p.hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
        if last and '10231' in str(last):
            print('TikTok primary extractor returned 10231',flush=True)
        try:
            return tiktok_public_page(url,folder)
        except Exception as exc:
            print('TikTok public page fallback:',type(exc).__name__,str(exc)[:120],flush=True)
            if any(marker in str(exc).lower() for marker in ('access restricted','login required','private media','http error 401','http error 403','http error 429')): raise
        # A Cobalt tunnel does not attest the TikTok media ID.
        if last and '10231' in str(last):
            raise ValueError('TIKTOK_UNAVAILABLE_10231') from None
        raise last
    raise last
def cobalt_extract(url,folder):
    import json
    endpoint='https://ohmydownload-cobalt.onrender.com'
    req=URLRequest(endpoint+'/',data=json.dumps({'url':url,'videoQuality':'720','downloadMode':'auto','alwaysProxy':True}).encode(),headers={'Content-Type':'application/json','Accept':'application/json'})
    opener=build_opener(NoRedirect())
    from urllib.error import HTTPError
    try:
        with opener.open(req,timeout=90) as response:
            result=json.loads(response.read(65536))
    except HTTPError as exc:
        try:
            code=json.loads(exc.read(65536)).get('error',{}).get('code','unknown')
        except (ValueError, AttributeError):
            code='unknown'
        if not isinstance(code,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,120}',code):
            code='unknown'
        raise ValueError(f'Cobalt HTTP {exc.code}: {code}') from None
    if result.get('status')!='tunnel':
        raise ValueError('Cobalt did not return a tunnel: '+str(result.get('error',{})))
    target=result.get('url','')
    p=urlparse(target)
    if p.scheme!='https' or p.netloc!='ohmydownload-cobalt.onrender.com' or p.path!='/tunnel':
        raise ValueError('Unexpected Cobalt tunnel')
    path=os.path.join(folder,'cobalt.mp4')
    with opener.open(URLRequest(target),timeout=90) as response, open(path,'wb') as out:
        total=0
        while True:
            chunk=response.read(65536)
            if not chunk: break
            total+=len(chunk)
            if total>500*1024*1024: raise ValueError('Too large')
            out.write(chunk)
    with open(path,'rb') as f:
        if b'ftyp' not in f.read(64): raise ValueError('Not MP4')
    return path
def extract(url,folder,expected_id=None):
    opts={'outtmpl':folder+'/video.%(ext)s','format':'best[ext=mp4][height<=1080]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]','merge_output_format':'mp4','noplaylist':True,'max_filesize':500*1024*1024,'socket_timeout':20,'retries':1,'quiet':True,'http_headers':{'Accept-Language':'en-US,en;q=0.9'},'enable_file_urls':False}
    if urlparse(url).hostname in ('facebook.com','www.facebook.com','m.facebook.com','fb.watch'):
        opts.update({'retries':3,'fragment_retries':3,'format':'best[ext=mp4][height<=1080]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best','postprocessors':[{'key':'FFmpegVideoConvertor','preferedformat':'mp4'}]})
        with yt_dlp.YoutubeDL(opts) as y:
            info=y.extract_info(url,download=False)
            if not info:
                raise ValueError('No video found')
            print('Facebook metadata resolved',flush=True)
            y.process_info(info)
    else:
        with yt_dlp.YoutubeDL(opts) as y:
            if urlparse(url).hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
                info=y.extract_info(url,download=False)
                if not isinstance(info,dict) or info.get('_type') in ('playlist','multi_video'):
                    raise ValueError('TikTok single media required')
                expected=re.search(r'/(?:video|photo|story)/(\d{15,25})(?:/|$)',urlparse(url).path)
                target_id=expected_id or (expected[1] if expected else None)
                if not target_id or str(info.get('id'))!=target_id:
                    raise ValueError('TikTok media ID mismatch')
                y.process_info(info)
            else:
                y.download([url])
    files=[f for f in os.listdir(folder) if f.endswith('.mp4')]
    if not files: raise ValueError('No MP4 available')
    path=os.path.join(folder,files[0])
    if os.path.getsize(path)>500*1024*1024: raise ValueError('Too large')
    return path
def validate(req):
    try:
        p=urlparse(req.url.strip()); h=p.hostname or ''
        valid=p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and h in ('instagram.com','www.instagram.com','facebook.com','www.facebook.com','m.facebook.com','fb.watch','tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','threads.net','www.threads.net','threads.com','www.threads.com')
    except ValueError:
        valid=False
    if not valid: raise HTTPException(400,'Use a valid supported HTTPS link.')

def quality_options(url,folder=None,quality=None):
    opts={'quiet':True,'noplaylist':True,'socket_timeout':15,'retries':1,'enable_file_urls':False,'max_filesize':500*1024*1024}
    if quality is not None:
        h=int(quality)
        opts.update({'outtmpl':folder+'/video.%(ext)s','format':f'best[height={h}][ext=mp4]/bestvideo[height={h}][ext=mp4]+bestaudio[ext=m4a]','merge_output_format':'mp4'})
    with yt_dlp.YoutubeDL(opts) as y:
        target=normalize(url)
        if urlparse(url).hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
            expected=re.search(r'/(?:video|photo|story)/(\d{15,25})(?:/|$)',urlparse(target).path)
            if not expected:
                raise ValueError('TikTok media ID could not be resolved')
            info=y.extract_info(url,download=False)
            if not isinstance(info,dict) or info.get('_type') in ('playlist','multi_video') or str(info.get('id'))!=expected[1]:
                raise ValueError('TikTok media ID mismatch')
            if quality is not None:
                y.process_info(info)
        else:
            info=y.extract_info(target,download=quality is not None)
    if not info: raise ValueError('No video metadata')
    if quality is not None:
        path=os.path.join(folder,'video.mp4')
        if not os.path.isfile(path) or os.path.getsize(path)>500*1024*1024: raise ValueError('No valid MP4 or file too large')
        return path
    heights=sorted({f['height'] for f in info.get('formats',[]) if isinstance(f.get('height'),int) and f.get('ext')=='mp4' and f.get('vcodec') not in (None,'none') and (f.get('acodec') not in (None,'none') or any(a.get('ext')=='m4a' and a.get('acodec') not in (None,'none') for a in info.get('formats',[])))},reverse=True)
    return {'title':info.get('title'),'duration':info.get('duration'),'qualities':heights[:10]}
@app.post('/info')
async def info(req:Request):
    validate(req)
    if urlparse(req.url.strip()).hostname in ('threads.net','www.threads.net','threads.com','www.threads.com'):
        return {'title':'Threads video (not yet verified)','duration':None,'qualities':[]}
    if slots.locked(): raise HTTPException(429,'Server busy. Try again shortly.')
    try:
        async with slots: return await asyncio.to_thread(quality_options,req.url.strip())
    except Exception as exc:
        msg=str(exc).lower()
        if 'login' in msg or 'registered users' in msg: raise HTTPException(422,'LOGIN_REQUIRED: Public video required.') from None
        if '10231' in msg and urlparse(req.url.strip()).hostname in ('tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
            return {'title':'TikTok video (not yet verified)','duration':None,'qualities':[]}
        print('Metadata failure:',type(exc).__name__,flush=True)
        raise HTTPException(422,'METADATA_FAILED: Could not retrieve quality options. Try automatic download.') from None
def download_with_quality(url,folder,quality):
    import subprocess
    try:
        return quality_options(url,folder,quality)
    except Exception as exc:
        if any(m in str(exc).lower() for m in ('login required','registered users','private','access restricted','http error 401','http error 403','http error 429','media id mismatch')):
            raise
        for name in os.listdir(folder):
            path=os.path.join(folder,name)
            if os.path.isdir(path): shutil.rmtree(path)
            else: os.unlink(path)
        path=fetch(url,folder)
        probe=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=height','-of','csv=p=0',path],capture_output=True,text=True,check=True,timeout=15)
        if probe.stdout.strip()!=str(quality):
            raise ValueError('Requested resolution unavailable; try automatic download')
        return path
@app.post('/download')
async def download(req:Request):
    validate(req)
    if req.quality is not None and not 1<=req.quality<=4320: raise HTTPException(400,'Invalid quality')
    if slots.locked(): raise HTTPException(429,'Server busy. Try again shortly.')
    folder=tempfile.mkdtemp()
    try:
        async with slots: path=await asyncio.to_thread(fetch,req.url.strip(),folder) if req.quality is None else await asyncio.to_thread(download_with_quality,req.url.strip(),folder,req.quality)
        return FileResponse(path,media_type='video/mp4',filename='OhMyDownload.mp4',background=BackgroundTask(shutil.rmtree,folder,ignore_errors=True))
    except Exception as exc:
        shutil.rmtree(folder,ignore_errors=True)
        msg=str(exc).lower()
        if 'registered users' in msg or 'login required' in msg:
            detail='LOGIN_REQUIRED: Extractor reports authentication is required; use an accessible public video.'
        elif 'threads_invalid_post' in msg or 'invalid_post' in msg:
            detail='THREADS_INVALID_POST: Threads returned an invalid post; check the original link.'
        elif 'threads_access_restricted' in msg:
            detail='THREADS_ACCESS_RESTRICTED: Public page unavailable or rate limited.'
        elif 'threads_browser_busy' in msg:
            detail='THREADS_BROWSER_BUSY: Try again shortly.'
        elif 'threads_navigation_timeout' in msg:
            detail='THREADS_NAVIGATION_TIMEOUT: Public page did not load within 25 seconds.'
        elif 'threads_dom_timeout' in msg:
            detail='THREADS_DOM_TIMEOUT: No video element or MP4 response within 12 seconds.'
        elif 'threads_library_extraction_failed' in msg:
            detail='THREADS_LIBRARY_EXTRACTION_FAILED: '+str(exc).split(':')[-1].strip()[:80]
        elif 'threads_no_public_mp4' in msg:
            detail='THREADS_NO_PUBLIC_MP4: No public MP4 source found.'
        elif 'cobalt_upstream_failed' in msg:
            match=re.search(r'cobalt http (\d{3}): ([a-z0-9_.-]+)',msg)
            detail='COBALT_UPSTREAM_FAILED: '+('HTTP '+match[1]+' ('+match[2]+')' if match else 'Fallback extraction failed.')
        elif 'tiktok_unavailable_10231' in msg or 'status code 10231' in msg:
            detail='TIKTOK_UNAVAILABLE_10231: TikTok reports this video unavailable to the extractor. Check that the original video is publicly accessible.'
        elif 'unsupported url' in msg:
            detail='UNSUPPORTED_URL: Extractor does not support this URL.'
        elif 'too large' in msg:
            detail='FILE_TOO_LARGE: Video exceeds the size limit.'
        elif 'timed out' in msg or 'timeout' in msg:
            detail='UPSTREAM_TIMEOUT: Media request timed out.'
        elif 'no video found' in msg:
            detail='NO_VIDEO_FOUND: Extractor could not locate video metadata.'
        else:
            detail='EXTRACTION_FAILED: Root cause not classified; inspect server logs.'
        print('Download failure:',detail,'exception:',type(exc).__name__,flush=True)
        raise HTTPException(422,detail) from None
