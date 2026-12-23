import secrets
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, UploadFile, File, Form, Request, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config as cfg, provider, video, reel, online
from .schemas import Metadata, Review, Comparison
from .storage import Store, now

WEB = cfg.ROOT / 'web'
API = '/api/v1'
TOKEN = secrets.token_urlsafe(32)
COOKIE = f'audit_token_{cfg.PORT}'
ORIGINS = {f'http://{host}:{cfg.PORT}' for host in ('127.0.0.1', 'localhost')}


@asynccontextmanager
async def lifespan(app):
    store = app.state.store = Store(cfg.DATA)
    store.thread.start()
    try:
        yield
    finally:
        store.stopping.set()
        store.thread.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])


@app.middleware('http')
async def local_only(request: Request, call_next):
    origin = request.headers.get('origin')
    if (origin and origin not in ORIGINS) or request.headers.get('sec-fetch-site') in ('cross-site', 'same-site'):
        return JSONResponse({'detail': '请求来源未授权'}, 403)
    if request.url.path.startswith('/api/'):
        token = request.headers.get('x-local-token') or request.cookies.get(COOKIE, '')
        if not secrets.compare_digest(token.encode(), TOKEN.encode()):
            return JSONResponse({'detail': '访问凭据已过期，请刷新页面'}, 401)
        if request.method in ('PATCH', 'POST'):
            length = request.headers.get('content-length', '')
            limit = 6 if request.url.path.endswith('/references') else cfg.MAX_VIDEO_MB + 1
            if not length.isdecimal() or int(length) > limit * 1024**2:
                return JSONResponse({'detail': '上传内容过大或缺少长度'}, 413)
    resp = await call_next(request)
    resp.headers['Content-Security-Policy'] = ("default-src 'self'; img-src 'self' blob: https:; media-src 'self' blob:; "
                                               "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
    resp.headers['Referrer-Policy'] = 'no-referrer'
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


@app.exception_handler(video.Problem)
async def problem(request, exc):
    return JSONResponse({'detail': str(exc)}, 400)


@app.exception_handler(KeyError)
async def missing(request, exc):
    return JSONResponse({'detail': '任务不存在或已过期'}, 404)


@app.get('/')
def index():
    response = FileResponse(WEB / 'index.html')
    response.set_cookie(COOKIE, TOKEN, httponly=True, samesite='strict', path='/api/')
    return response


@app.get(API + '/health')
def health():
    services = {name: dict(model=cfg.model(name), configured=name == 'mock' or bool(cfg.api_key(name)))
                for name in cfg.providers()}
    return dict(provider=cfg.PROVIDER, services=services, **services[cfg.PROVIDER], max_seconds=cfg.MAX_SECONDS,
                max_video_mb=cfg.MAX_VIDEO_MB, retention_days=cfg.DAYS, max_calls=cfg.MAX_CALLS)


@app.post(API + '/references/search')
def search_pictures(body: online.Query):
    result = online.search(body)
    if len(result['photos']) < 3:
        online.supplement(result, body, app.state.store.all())
    return result


@app.post(API + '/references')
def references(file: UploadFile):
    raw = file.file.read(5 * 1024**2 + 1)
    if len(raw) > 5 * 1024**2:
        raise video.Problem('参考图不能超过 5 MB')
    rid = 'ref_' + uuid4().hex
    video.reference(raw, app.state.store.refs / (rid + '.jpg'))
    return {'reference_id': rid}


@app.post(API + '/jobs', status_code=202)
def create(metadata: str = Form(...),
           video_upload: UploadFile | None = File(None, alias='video')):
    try:
        meta = Metadata.model_validate_json(metadata)
    except ValidationError as exc:
        raise video.Problem('请检查景点、参考图、来源链接及采样设置') from exc
    meta.provider = meta.provider or cfg.PROVIDER
    if meta.provider != 'qwen' and any(t.online_photos for t in meta.landmarks):
        raise video.Problem('联网参考图仅支持千问，请切换模型或移除网络图片')
    provider.get_provider(meta.provider)
    upload = video_upload
    if upload is None:
        code, meta.source_url = reel.canonical(meta.source_url)
        temp = Path(tempfile.mkdtemp(dir=cfg.DATA, prefix='upload_'))
        try:
            return app.state.store.submit(temp, meta, {'source': 'reel'}, f'Reel · {code}')
        finally:
            shutil.rmtree(temp, ignore_errors=True)
    if not upload.filename or not upload.size:
        raise video.Problem('视频文件为空')
    if upload.size > cfg.MAX_VIDEO_MB * 1024**2:
        raise video.Problem(f'视频不能超过 {cfg.MAX_VIDEO_MB} MB')
    name = Path(upload.filename).name
    ext = Path(name).suffix.lower()
    if ext not in ('.mp4', '.webm'):
        raise video.Problem('仅支持 MP4 / WebM 视频')
    temp = Path(tempfile.mkdtemp(dir=cfg.DATA, prefix='upload_'))
    try:
        path = temp / ('video' + ext)
        with path.open('wb') as out:
            shutil.copyfileobj(upload.file, out)
        return app.state.store.submit(temp, meta, video.probe(path), name[:200])
    finally:
        shutil.rmtree(temp, ignore_errors=True)


@app.get(API + '/jobs')
def history(q: str = ''):
    return [{k: d[k] for k in ('job_id','filename','status','created_at','metadata','provider')}
            for d in app.state.store.all() if q.lower() in
            (d['filename'] + ' ' + ' '.join(t['name'] for t in d['metadata']['landmarks'])).lower()]


@app.get(API + '/jobs/{jid}')
def job(jid: str):
    store = app.state.store
    doc = store.get(jid)
    if (doc['status'] == 'failed' and doc['media'].get('source') == 'reel'
            and not doc['media'].get('format')):
        meta = doc['metadata']
        doc['available_reel'] = store.matching_reel(meta['source_url'], meta['sampling_fps'])
    return doc


@app.get(API + '/jobs/{jid}/result')
def result(jid: str):
    doc = job(jid)
    if 'results' not in doc:
        raise HTTPException(409, '任务尚无可用结果')
    return doc


@app.get(API + '/jobs/{jid}/media')
def media(jid: str):
    fmt = job(jid)['media'].get('format')
    if not fmt:
        raise HTTPException(404, '未取得可播放画面')
    path = cfg.DATA / jid / ('video.' + fmt)
    if not path.is_file():
        raise HTTPException(404, '本地视频缺失')
    return FileResponse(path, media_type='video/' + fmt)


@app.get(API + '/jobs/{jid}/evidence/{frame_id}')
def evidence(jid: str, frame_id: str):
    doc = result(jid)
    rows = doc['results'] + doc.get('independent_review', {}).get('results', [])
    if not any(frame_id in s['evidence_frame_ids'] for r in rows for s in r['segments']):
        raise HTTPException(404, '没有该帧证据')
    path = cfg.DATA / jid / 'evidence' / (frame_id + '.jpg')
    if not path.is_file():
        raise HTTPException(404, '截图缺失')
    return FileResponse(path)


@app.patch(API + '/jobs/{jid}/review')
def review(jid: str, body: Review):
    store = app.state.store
    with store.lock:
        doc = result(jid)
        for row in doc['results']:
            if row['landmark_id'] == body.landmark_id:
                row['review'] = dict(decision=body.decision, note=body.note, reviewed_at=now())
                store.save(doc)
                return row
    raise HTTPException(404, '景点不存在')


@app.post(API + '/jobs/{jid}/cancel')
def cancel(jid: str):
    return app.state.store.cancel(jid)


@app.post(API + '/jobs/{jid}/retry', status_code=202)
def retry(jid: str):
    return rerun(jid)


@app.post(API + '/jobs/{jid}/compare', status_code=202)
def compare(jid: str, body: Comparison):
    return rerun(jid, body)


def rerun(jid, comparison=None):
    store = app.state.store
    with store.lock:
        doc = job(jid)
        allowed = {'failed', 'partial', 'cancelled', 'paused'}
        if comparison and doc['provider'] == 'qwen' and doc['media'].get('format'):
            allowed.add('completed')
        elif comparison:
            raise video.Problem('只能对已有本地画面的千问任务补图复审')
        if doc['status'] not in allowed:
            raise video.Problem('当前状态或模型服务不支持重试，请重新提交')
        meta = Metadata(**{k:v for k,v in doc['metadata'].items() if k in Metadata.model_fields})
        meta.provider = doc['provider']
        if comparison:
            if set(comparison.photos) != {target.id for target in meta.landmarks}:
                raise video.Problem('参考图与原有审核目标不一致')
            for target in meta.landmarks:
                target.online_photos = comparison.photos[target.id]
        provider.get_provider(meta.provider)
        folder = cfg.DATA / jid
        temp = Path(tempfile.mkdtemp(dir=cfg.DATA, prefix='upload_'))
        try:
            if doc['media'].get('source') == 'reel' and not doc['media'].get('format'):
                return store.submit(temp, meta, {'source':'reel'}, doc['filename'], original=folder)
            media_path = folder / ('video.' + doc['media']['format'])
            if not media_path.is_file():
                raise video.Problem('本地视频缺失，请重新提交')
            shutil.copyfile(media_path, temp / media_path.name)
            info = doc['media'].copy()
            if comparison:
                info['comparison_of'] = jid
            if info.get('source') == 'reel':
                info.update(capture_seconds=0, reused=True)
            return store.submit(temp, meta, info, doc['filename'], original=folder)
        finally:
            shutil.rmtree(temp, ignore_errors=True)


@app.delete(API + '/jobs/{jid}', status_code=204)
def delete(jid: str):
    app.state.store.delete(jid)
    return Response(status_code=204)


app.mount('/assets', StaticFiles(directory=WEB), name='assets')
