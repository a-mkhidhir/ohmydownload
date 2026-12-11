import os,tempfile,shutil,asyncio
from urllib.parse import urlparse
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
def fetch(url,folder):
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
