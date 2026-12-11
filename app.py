import os,tempfile,shutil,asyncio
from urllib.parse import urlparse, parse_qs, urljoin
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
        m=re.match(r'^/(reel|reels|p|tv)/([A-Za-z0-9_-]+)/?
    with yt_dlp.YoutubeDL({'outtmpl':folder+'/video.%(ext)s','format':'best[ext=mp4][height<=1080]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]','merge_output_format':'mp4','noplaylist':True,'max_filesize':500*1024*1024,'socket_timeout':20,'retries':1,'quiet':True,'enable_file_urls':False}) as y:
        y.download([url])
    files=[f for f in os.listdir(folder) if f.endswith('.mp4')]
    if not files: raise ValueError('No MP4 available')
    path=os.path.join(folder,files[0])
    if os.path.getsize(path)>500*1024*1024: raise ValueError('Too large')
    return path
@app.post('/download')
async def download(req:Request):
    try:
        p=urlparse(req.url.strip()); h=p.hostname or ''
        valid=p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and h in ('instagram.com','www.instagram.com','facebook.com','www.facebook.com','m.facebook.com','fb.watch','tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','threads.net','www.threads.net','threads.com','www.threads.com')
    except ValueError:
        valid=False
    if not valid: raise HTTPException(400,'Use a valid supported HTTPS link.')
    if slots.locked(): raise HTTPException(429,'Server busy. Try again shortly.')
    folder=tempfile.mkdtemp()
    try:
        async with slots: path=await asyncio.to_thread(fetch,req.url.strip(),folder)
        return FileResponse(path,media_type='video/mp4',filename='OhMyDownload.mp4',background=BackgroundTask(shutil.rmtree,folder,ignore_errors=True))
    except Exception as exc:
        print('Download failed:',type(exc).__name__,flush=True)
        shutil.rmtree(folder,ignore_errors=True)
        raise HTTPException(422,'Instagram may require login or restrict this video.' if h in ('instagram.com','www.instagram.com') else 'Video unavailable, too large, or platform blocked the download.')
,p.path)
        if m:
            return 'https://www.instagram.com/'+('reel' if m[1]=='reels' else m[1])+'/'+m[2]+'/'
        if p.path.startswith('/accounts/login'):
            url=urljoin('https://www.instagram.com/',parse_qs(p.query).get('next',[''])[0])
            continue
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
def fetch(url,folder):
    try:
        url=normalize(url)
    except Exception:
        pass
    with yt_dlp.YoutubeDL({'outtmpl':folder+'/video.%(ext)s','format':'best[ext=mp4][height<=1080]/best[ext=mp4]','noplaylist':True,'max_filesize':500*1024*1024,'socket_timeout':20,'retries':1,'quiet':True,'enable_file_urls':False}) as y:
        y.download([url])
    files=[f for f in os.listdir(folder) if f.endswith('.mp4')]
    if not files: raise ValueError('No MP4 available')
    path=os.path.join(folder,files[0])
    if os.path.getsize(path)>500*1024*1024: raise ValueError('Too large')
    return path
@app.post('/download')
async def download(req:Request):
    try:
        p=urlparse(req.url.strip()); h=p.hostname or ''
        valid=p.scheme=='https' and not p.username and not p.password and p.port in (None,443) and h in ('instagram.com','www.instagram.com','facebook.com','www.facebook.com','m.facebook.com','fb.watch','tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','threads.net','www.threads.net','threads.com','www.threads.com')
    except ValueError:
        valid=False
    if not valid: raise HTTPException(400,'Use a valid supported HTTPS link.')
    if slots.locked(): raise HTTPException(429,'Server busy. Try again shortly.')
    folder=tempfile.mkdtemp()
    try:
        async with slots: path=await asyncio.to_thread(fetch,req.url.strip(),folder)
        return FileResponse(path,media_type='video/mp4',filename='OhMyDownload.mp4',background=BackgroundTask(shutil.rmtree,folder,ignore_errors=True))
    except Exception:
        shutil.rmtree(folder,ignore_errors=True)
        raise HTTPException(422,'Video unavailable, too large, or platform blocked the download.')
