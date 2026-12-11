import os,tempfile,shutil,asyncio
from urllib.parse import urlparse, parse_qs, urljoin, quote
from urllib.request import Request as URLRequest, build_opener, HTTPRedirectHandler
import re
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
def threads_browser(url,folder):
    from playwright.sync_api import sync_playwright
    from playwright.sync_api import TimeoutError as BrowserTimeout
    if not threads_slot.acquire(blocking=False):
        raise ValueError('THREADS_BROWSER_BUSY')
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                page=browser.new_page(accept_downloads=False)
                def route_request(route):
                    p=urlparse(route.request.url)
                    h=p.hostname or ''
                    allowed=h in ('threads.com','www.threads.com','threads.net','www.threads.net','www.instagram.com','static.cdninstagram.com') or h.endswith(('.fbcdn.net','.cdninstagram.com','.threads.com','.threads.net','.instagram.com','.facebook.com'))
                    if p.scheme=='https' and allowed and not p.username and not p.password and p.port in (None,443) and route.request.resource_type not in ('image','font'):
                        route.continue_()
                    else:
                        route.abort()
                targets=[]
                def capture(response):
                    p=urlparse(response.url)
                    if response.status in (200,206) and p.scheme=='https' and (p.hostname or '').endswith(('.fbcdn.net','.cdninstagram.com')) and response.headers.get('content-type','').startswith('video/mp4'):
                        targets.append(response.url)
                page.on('response',capture)
                page.route('**/*',route_request)
                print('Threads: navigation started',flush=True)
                try:
                    response=page.goto(url,wait_until='domcontentloaded',timeout=25000)
                except BrowserTimeout:
                    raise ValueError('THREADS_NAVIGATION_TIMEOUT') from None
                if response and response.status in (401,403,429): raise ValueError('THREADS_ACCESS_RESTRICTED')
                if 'invalid_post' in page.url: raise ValueError('THREADS_INVALID_POST')
                if '/login' in urlparse(page.url).path: raise ValueError('Login required')
                print('Threads: navigation complete',response.status if response else None,'title:',page.title()[:100],flush=True)
                try:
                    page.locator('video').first.wait_for(state='attached',timeout=12000)
                except BrowserTimeout:
                    if not targets:
                        print('Threads DOM diagnostic:', 'videos',page.locator('video').count(),'scripts',page.locator('script').count(),'login links',page.locator('a[href*="login"]').count(),flush=True)
                        raise ValueError('THREADS_DOM_TIMEOUT') from None
                targets.extend(page.locator('video').evaluate_all("(vs)=>vs.flatMap(v=>[v.currentSrc,v.src,...Array.from(v.querySelectorAll('source'),s=>s.src)])"))
                print('Threads: media candidates',len(targets),flush=True)
            finally:
                browser.close()
        opener=build_opener(NoRedirect())
        for target in dict.fromkeys(targets[:10]):
            p=urlparse(target); h=p.hostname or ''
            if p.scheme!='https' or p.username or p.password or p.port not in (None,443) or not h.endswith(('.fbcdn.net','.cdninstagram.com')): continue
            path=os.path.join(folder,'threads.mp4')
            with opener.open(URLRequest(target),timeout=30) as response,open(path,'wb') as out:
                if not response.headers.get('Content-Type','').startswith('video/'): continue
                total=0
                while True:
                    chunk=response.read(65536)
                    if not chunk: break
                    total+=len(chunk)
                    if total>500*1024*1024: raise ValueError('Too large')
                    out.write(chunk)
            with open(path,'rb') as f:
                if b'ftyp' in f.read(64): return path
        raise ValueError('THREADS_NO_PUBLIC_MP4')
    finally:
        threads_slot.release()

def fetch(url,folder):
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
            return extract(candidate,folder)
        except Exception as exc:
            last=exc
            if 'only available for registered users' in str(exc).lower() or 'login required' in str(exc).lower():
                raise
            for f in os.listdir(folder):
                os.unlink(os.path.join(folder,f))
    if p.hostname in ('facebook.com','www.facebook.com','m.facebook.com','fb.watch','threads.net','www.threads.net','threads.com','www.threads.com'):
        try:
            return cobalt_extract(url,folder)
        except Exception as exc:
            print('Cobalt fallback failed:',type(exc).__name__,str(exc)[:300],flush=True)
            raise ValueError('COBALT_UPSTREAM_FAILED: '+str(exc)[:160]) from None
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
def extract(url,folder):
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
        info=y.extract_info(normalize(url),download=quality is not None)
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
        print('Metadata failure:',type(exc).__name__,flush=True)
        raise HTTPException(422,'METADATA_FAILED: Could not retrieve quality options. Try automatic download.') from None
@app.post('/download')
async def download(req:Request):
    validate(req)
    if req.quality is not None and not 1<=req.quality<=4320: raise HTTPException(400,'Invalid quality')
    if slots.locked(): raise HTTPException(429,'Server busy. Try again shortly.')
    folder=tempfile.mkdtemp()
    try:
        async with slots: path=await asyncio.to_thread(fetch,req.url.strip(),folder) if req.quality is None else await asyncio.to_thread(quality_options,req.url.strip(),folder,req.quality)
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
        elif 'threads_no_public_mp4' in msg:
            detail='THREADS_NO_PUBLIC_MP4: No public MP4 source found.'
        elif 'cobalt_upstream_failed' in msg:
            match=re.search(r'cobalt http (\d{3}): ([a-z0-9_.-]+)',msg)
            detail='COBALT_UPSTREAM_FAILED: '+('HTTP '+match[1]+' ('+match[2]+')' if match else 'Fallback extraction failed.')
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
