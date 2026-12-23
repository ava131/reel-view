import io
import json
import time
from threading import Event
import av
import httpx
from PIL import Image
import pytest
from fastapi.testclient import TestClient

from backend.app import config as cfg, provider, video
from backend.app.main import app
from backend.app.schemas import Landmark
from backend.app.storage import ACTIVE

API = '/api/v1'
JOBS = API + '/jobs'
META = dict(sampling_fps=5, landmarks=[
    dict(id='a', name='红色目标'), dict(id='b', name='蓝色目标'), dict(id='c', name='其他')])


def clip(fmt='mp4', pts=None, size=(320, 180)):
    out = io.BytesIO()
    with av.open(out, mode='w', format=fmt) as container:
        stream = container.add_stream('libx264' if fmt == 'mp4' else 'libvpx-vp9', rate=20)
        stream.width, stream.height = size
        stream.pix_fmt = 'yuv420p'
        for i in (range(60) if pts is None else pts):
            color = 'red' if 6 <= i < 13 or 36 <= i < 46 else 'blue' if i >= 50 else 'gray'
            frame = av.VideoFrame.from_image(Image.new('RGB', size, color))
            frame.pts = i
            container.mux(stream.encode(frame))
        container.mux(stream.encode())
    return out.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, 'PROVIDER', 'mock')
    monkeypatch.setattr(cfg, 'ENV_KEYS', {key: '' for key in cfg.KEY_NAMES.values()})
    monkeypatch.setattr(cfg, 'DATA', tmp_path)
    with TestClient(app, base_url=f'http://127.0.0.1:{cfg.PORT}') as c:
        assert c.get(API + '/health').status_code == 401
        assert c.get('/').status_code == 200
        yield c


def create(c, meta=META, fmt='mp4', content=None):
    return c.post(JOBS, data={'metadata': json.dumps(meta)}, files={'video': (
        'clip.' + fmt, clip(fmt) if content is None else content, 'video/' + fmt)})


def wait(c, path):
    for _ in range(250):
        doc = c.get(path).json()
        if doc['status'] not in ACTIVE:
            return doc
        time.sleep(.02)
    pytest.fail('worker timeout')


@pytest.mark.parametrize('fmt', ['mp4', 'webm'])
def test_lifecycle(client, fmt):
    buf = io.BytesIO()
    Image.new('RGB', (320, 200), 'red').save(buf, 'PNG')
    rid = client.post(API + '/references', files={'file': ('r.png', buf.getvalue())}).json()['reference_id']
    meta = json.loads(json.dumps(META))
    meta['landmarks'][0]['reference_ids'] = [rid]
    resp = create(client, meta, fmt)
    assert resp.status_code == 202, resp.text
    jid = resp.json()['job_id']
    folder = cfg.DATA / jid
    path = JOBS + '/' + jid
    doc = wait(client, path)
    assert doc['status'] == 'completed', doc
    assert doc['coverage']['analyzed_frames'] == 15
    assert doc['coverage']['verified_frames'] > 0
    res = client.get(path + '/result').json()['results']
    assert [r['status'] for r in res] == ['detected', 'detected', 'not_detected']
    segs = res[0]['segments']
    assert len(segs) == 2
    assert segs[0]['start_ms'] == 300
    assert segs[1]['start_ms'] == 1800
    for s in segs:
        for fid in s['evidence_frame_ids']:
            shot = client.get(path + '/evidence/' + fid)
            assert shot.status_code == 200
            assert Image.open(io.BytesIO(shot.content)).getpixel((10, 10))[0] > 200
    assert client.get(path + '/evidence/f_9999999').status_code == 404
    part = client.get(path + '/media', headers={'Range': 'bytes=0-19'})
    assert part.status_code == 206 and len(part.content) == 20
    saved = client.patch(path + '/review', json=dict(landmark_id='a', decision='uncertain', note='检查')).json()
    assert saved['status'] == 'detected'
    assert client.get(path).json()['results'][0]['review']['note'] == '检查'
    assert not (folder / 'work').exists()
    assert client.delete(path).status_code == 204 and not folder.exists()
    assert client.get(path).status_code == 404


def test_reject(client):
    assert client.get(API + '/health', headers={'Origin': 'https://invalid.example'}).status_code == 403
    assert client.get(API + '/health', headers={'Host': 'other.example'}).status_code == 400
    assert create(client, content=b'not a movie').status_code == 400
    assert create(client, {**META, 'landmarks':[dict(id='a', name='x', reference_ids=['../x'])]}).status_code == 400
    assert client.post(API + '/references', files={'file': ('a.jpg', b'bad')}).status_code == 400
    assert client.post(JOBS, data={'metadata':json.dumps(META)}).status_code == 400


def test_gap(client):
    path = JOBS + '/' + create(client, content=clip(pts=[0, 1, 2, 22, 23, 24])).json()['job_id']
    doc = wait(client, path)
    assert doc['status'] == 'partial'
    assert doc['coverage']['missing_intervals']
    assert all(row['status'] == 'uncertain' for row in doc['results'])


def test_bad_model_output(tmp_path):
    target = Landmark(id='lm', name='test')
    frame = video.Frame(0, tmp_path / 'f_0000000.jpg')
    for raw in ('{}', 'oops', json.dumps(dict(findings=[dict(landmark_id='lm', status='detected',
            confidence_level='high', reason='fake', frame_ids=['unknown'])]))):
        with pytest.raises(video.Problem):
            provider.validate(raw, [target], [frame])


def test_partial_and_retry(client, monkeypatch):
    orig = provider.Mock.analyze
    def fail(self, *args):
        if self.stats['calls']:
            raise video.Problem('429')
        return orig(self, *args)
    monkeypatch.setattr(provider.Mock, 'analyze', fail)
    path = JOBS + '/' + create(client).json()['job_id']
    doc = wait(client, path)
    assert doc['status'] == 'partial' and not doc['coverage']['is_complete']
    assert doc['coverage']['analyzed_frames'] == 12
    assert all(row['status'] == 'uncertain' for row in doc['results'])
    monkeypatch.setattr(provider.Mock, 'analyze', orig)
    new = JOBS + '/' + client.post(path + '/retry').json()['job_id']
    assert new != path and wait(client, new)['status'] == 'completed'


def test_cancel(client, monkeypatch):
    start, release = Event(), Event()
    orig = provider.Mock.analyze
    def blocked(self, *args):
        start.set()
        release.wait(3)
        return orig(self, *args)
    monkeypatch.setattr(provider.Mock, 'analyze', blocked)
    path = JOBS + '/' + create(client).json()['job_id']
    assert start.wait(2)
    queued = JOBS + '/' + create(client).json()['job_id']
    assert client.post(queued + '/cancel').json()['status'] == 'cancelled'
    client.post(path + '/cancel')
    release.set()
    assert wait(client, path)['status'] == 'cancelled'


def test_api_limits(monkeypatch):
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'GEMINI_API_KEY': 'dummy'})
    monkeypatch.setattr(cfg, 'BUDGET', 0)
    stats = provider.usage()
    gem = provider.Gemini(stats, lambda: None)
    monkeypatch.setattr(httpx, 'post', lambda *a, **kw: httpx.Response(429))
    monkeypatch.setattr(time, 'sleep', lambda _: None)
    with pytest.raises(video.Problem, match='429'):
        gem.analyze([], [], None, False)
    assert stats['calls'] == 3
    monkeypatch.setattr(cfg, 'MAX_CALLS', 3)
    with pytest.raises(video.Limit):
        gem.analyze([], [], None, False)


@pytest.mark.parametrize('service', ['gemini', 'qwen'])
def test_cloud_routing(client, monkeypatch, service):
    monkeypatch.setattr(cfg, 'PROVIDER', 'gemini')
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'GEMINI_API_KEY': 'google-test', 'DASHSCOPE_API_KEY': 'ali-test'})
    monkeypatch.setattr(cfg, 'BUDGET', 0)
    monkeypatch.setattr(cfg, 'QWEN_INPUT', 1.0)
    monkeypatch.setattr(cfg, 'QWEN_OUTPUT', 2.0)
    health = client.get(API + '/health')
    assert set(health.json()['services']) == {'qwen', 'gemini'}
    assert 'ali-test' not in health.text and 'google-test' not in health.text
    calls = []

    def response(url, json, headers, **kwargs):
        import json as codec
        calls.append(url)
        if service == 'qwen':
            assert url == cfg.QWEN_BASE + '/chat/completions'
            assert headers == {'Authorization': 'Bearer ali-test'}
            assert json['model'] == cfg.QWEN_MODEL and not json['enable_thinking']
            assert json['response_format']['type'] == 'json_object'
            assert 'JSON' in json['messages'][0]['content']
            parts = json['messages'][1]['content']
            assert parts[2]['image_url']['url'].startswith('data:image/jpeg;base64,')
            assert parts[4]['image_url']['url'].startswith('data:image/jpeg;base64,')
        else:
            assert url.startswith('https://generativelanguage.googleapis.com/')
            assert headers == {'x-goog-api-key': 'google-test'}
            parts = json['contents'][0]['parts']
            assert parts[2]['inlineData']['mimeType'] == 'image/jpeg'
        assert 'example.org' not in str(json)
        fid = parts[3]['text'].split('frame_id=')[1].split()[0]
        raw = codec.dumps({'findings':[dict(landmark_id='a', status='detected',
            confidence_level='high', frame_ids=[fid], reason='fixture')]})
        if service == 'qwen':
            return httpx.Response(200, json={'usage':{'prompt_tokens':20,'completion_tokens':10},
              'choices':[{'finish_reason':'stop','message':{'content':raw}}]})
        return httpx.Response(200, json={'usageMetadata':{'promptTokenCount':20,'candidatesTokenCount':10},
            'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':raw}]}}]})

    monkeypatch.setattr(httpx, 'post', response)
    buf = io.BytesIO()
    Image.new('RGB', (320, 200), 'red').save(buf, 'PNG')
    rid = client.post(API + '/references', files={'file': ('r.png', buf.getvalue())}).json()['reference_id']
    meta = dict(**META, provider=service, source_url='https://example.org/')
    meta['landmarks'] = [dict(id='a', name='target', reference_ids=[rid])]
    path = JOBS + '/' + create(client, meta).json()['job_id']
    doc = wait(client, path)
    assert doc['status'] == 'completed' and doc['coverage']['verified_frames'] > 0
    assert doc['results'][0]['status'] == 'detected'
    assert doc['model'] == cfg.model(service) and doc['provider'] == service
    assert doc['usage']['calls'] == len(calls) and len(calls) >= 3
    assert doc['usage']['input_tokens'] == len(calls) * 20
    assert doc['usage']['output_tokens'] == len(calls) * 10
    if service == 'qwen':
        assert doc['usage']['estimated_usd'] == pytest.approx(40e-6 * len(calls))


def test_no_cloud_fallback(client, monkeypatch):
    monkeypatch.setattr(cfg, 'PROVIDER', 'gemini')
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'GEMINI_API_KEY':'test', 'DASHSCOPE_API_KEY':''})
    result = create(client, dict(**META, provider='qwen'))
    assert result.status_code == 400 and 'DASHSCOPE_API_KEY' in result.text
    assert not client.get(JOBS).json()


def test_qwen_rejects_invented_ids_and_truncation(monkeypatch):
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'DASHSCOPE_API_KEY':'test'})
    engine = provider.Qwen(provider.usage('qwen'), lambda:None)
    raw = json.dumps({'findings':[dict(landmark_id='a', status='detected',
        confidence_level='high', frame_ids=['f_fake'], reason='invalid')]})
    for finish in ['length', 'stop']:
        res = httpx.Response(200, json={'choices':[{'finish_reason':finish,'message':{'content':raw}}]})
        with pytest.raises(video.Problem):
            engine.parse(res, [Landmark(id='a',name='test')], [])


def test_public_link(client, monkeypatch):
    from backend.app import reel
    seen = []
    def capture(source, folder, fps, update, check):
        seen.append(source)
        check()
        path = folder / 'video.mp4'
        path.write_bytes(clip())
        return dict(video.probe(path), source='reel')
    monkeypatch.setattr(reel, 'capture', capture)
    url = 'https://www.instagram.com/reel/TESTmovie01/?tracking=ignored#ignore'
    resp = client.post(JOBS, data={'metadata':json.dumps(dict(**META, source_url=url))})
    assert resp.status_code == 202
    path = JOBS + '/' + resp.json()['job_id']
    doc = wait(client, path)
    assert doc['status'] == 'completed'
    assert seen == ['https://www.instagram.com/reel/TESTmovie01/']
    assert doc['metadata']['source_url'] == seen[0]
    assert doc['media']['source'] == 'reel'
    assert client.get(path + '/media').status_code == 200
    assert client.delete(path).status_code == 204


@pytest.mark.parametrize('url', ['https://localhost/reel/test01/', 'https://instagram.com.evil.com/reel/test01/',
    'https://www.instagram.com:9443/reel/test01/', 'https://www.instagram.com/accounts/login/',
    'https://instagram.com/reel/test01/../other', 'https://www.instagram.com/reel/abc%2Fdef/'])
def test_invalid_reel(client, url):
    assert client.post(JOBS, data={'metadata':json.dumps(dict(**META, source_url=url))}).status_code == 400
    assert client.get(JOBS).json() == []


def test_unavailable_reel(client,monkeypatch):
    from backend.app import reel
    def unavailable(*args):
        raise video.Problem('未找到公开播放器')
    monkeypatch.setattr(reel, 'capture', unavailable)
    info=dict(**META, source_url='https://instagram.com/reel/TESTmovie01/')
    path=JOBS + '/' + client.post(JOBS, data={'metadata':json.dumps(info)}).json()['job_id']
    doc=wait(client,path)
    assert doc['status']=='failed' and 'results' not in doc
    assert client.get(path+'/media').status_code==404
    assert client.post(path+'/retry').status_code==202


def test_bailian_not_activated(monkeypatch):
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'DASHSCOPE_API_KEY':'test'})
    monkeypatch.setattr(cfg, 'BUDGET', 0)
    monkeypatch.setattr(httpx, 'post', lambda *a,**kw: httpx.Response(403,json={'error':{'code':'AccessDenied.Unpurchased'}}))
    engine=provider.Qwen(provider.usage('qwen'),lambda:None)
    with pytest.raises(video.Problem,match='AccessDenied.Unpurchased'):
        engine.analyze([],[],None,False)
    assert engine.stats['calls']==1


@pytest.mark.parametrize('url', ['http://photos.example.com/a', 'https://127.0.0.1/a',
    'https://a.local/a','https://a.example.com:8765/a','https://login@photos.example.com/a',
    'https://example.com/x?token=secret','data:image/jpeg;base64,QQ=='])
def test_public_images_only(url):
    with pytest.raises(ValueError):
        Landmark(id='a', name='A', online_photos=[dict(url=url)])


def test_online_search_and_comparison(client, monkeypatch):
    monkeypatch.setattr(cfg, 'PROVIDER', 'qwen')
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'DASHSCOPE_API_KEY':'ali-test'})
    monkeypatch.setattr(cfg, 'BUDGET', 0)
    urls = ['https://cdn.example.com/one.jpg', 'https://cdn.example.com/two.jpg']
    sent = []

    def response(url, json, headers, **kwargs):
        import json as codec
        assert headers == {'Authorization':'Bearer ali-test'}
        if url == cfg.QWEN_BASE + '/responses':
            assert json['tools'] == [{'type':'web_search_image'}] and json['store'] is False
            images = [dict(index=i, url=u, title='黄龙洞 photo title') for i,u in enumerate(urls + urls + ['http://localhost/a'])]
            return httpx.Response(200, json=dict(output=[
                dict(type='web_search_image_call', status='completed', output=codec.dumps(images)),
                dict(type='message', content=[dict(text='[1,1,4,87] https://fake.example.org/a.jpg')])]))
        assert url == cfg.QWEN_BASE + '/chat/completions'
        parts = json['messages'][1]['content']
        assert 'photo title' not in str(parts)
        images = [p['image_url']['url'] for p in parts if p['type'] == 'image_url']
        assert images[1].startswith('data:image/jpeg;base64,')
        sent.append(images[0])
        raw = codec.dumps(dict(findings=[dict(landmark_id='a', status='not_detected',
            confidence_level='high', frame_ids=[], reason='fixture')]))
        return httpx.Response(200, json={'usage':{'prompt_tokens':20,'completion_tokens':10},
            'choices':[{'finish_reason':'stop','message':{'content':raw}}]})

    monkeypatch.setattr(httpx, 'post', response)
    result = client.post(API+'/references/search', json=dict(name='黄龙洞',location='张家界',angle='入口'))
    assert result.status_code == 200
    chosen = result.json()['photos']
    assert [p.pop('recommended') for p in chosen] == [True,False]
    assert [p['url'] for p in chosen] == urls[::-1]
    meta = dict(provider='gemini', landmarks=[dict(id='a',name='黄龙洞',online_photos=chosen[:1])])
    assert create(client, meta).status_code == 400
    meta['provider'] = 'qwen'
    path = JOBS + '/' + create(client,meta).json()['job_id']
    original = wait(client,path)
    assert original['status']=='completed' and not original['warnings']
    assert sent and set(sent)=={urls[1]}
    sent.clear()
    for bad in [{'x':chosen},{'a':[]},{'a':chosen*2}]:
        assert client.post(path+'/compare',json={'photos':bad}).status_code in (400,422)
    new = client.post(path+'/compare',json={'photos':{'a':chosen[1:]}}).json()['job_id']
    doc = wait(client,JOBS+'/'+new)
    assert doc['status']=='completed' and doc['media']['comparison_of']==original['job_id']
    assert sent and set(sent)=={urls[0]}
    assert client.get(path).json()==original
    assert not list(cfg.DATA.rglob('*.jpg'))


def test_unavailable_remote_photo(monkeypatch):
    monkeypatch.setattr(cfg, 'BUDGET', 0)
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'DASHSCOPE_API_KEY':'ali-test'})
    monkeypatch.setattr(httpx,'post',lambda *a,**kw:httpx.Response(400,text='Failed to download image'))
    engine = provider.Qwen(provider.usage('qwen'),lambda:None)
    target = Landmark(id='a',name='A',online_photos=[dict(url='https://cdn.example.org/a.jpg')])
    with pytest.raises(video.Problem,match='无法读取所选网络图片'):
        engine.analyze([target],[],None,False)


@pytest.mark.parametrize('match,checked,confidence,expected', [
    ('high','detected','high','high'), ('medium','detected','high','medium'),
    ('high','detected','medium','medium'), ('high','uncertain','low','low'),
    ('high','not_detected','medium','low')])
def test_original_reference_and_frame_judgments(tmp_path,monkeypatch,match,checked,confidence,expected):
    from backend.app import audit
    from backend.app.schemas import Metadata, Finding
    meta = Metadata(provider='qwen', landmarks=[dict(id='a', name='地标',location='湖南',
        visual_criteria='外观提示',reference_ids=['ref_'+'a'*32],
        online_photos=[dict(url='https://cdn.example.com/photo.jpg')])])
    calls = []
    class Engine:
        def analyze(self, targets, frames, refs, fine):
            target, = targets
            calls.append((fine, bool(target.online_photos)))
            if not target.online_photos:
                assert not (target.reference_ids or target.visual_criteria)
                assert target.location=='湖南' and frames[0].ms==900 and frames[0].path.is_file()
                return [Finding(landmark_id='a', status=checked, confidence_level=confidence,
                    frame_ids=[] if checked=='not_detected' else [frames[0].id], reason='原帧判断')]
            return [Finding(landmark_id='a', status='detected' if fine else 'uncertain',
                confidence_level=match, frame_ids=[frames[0].id], reason='带图精查' if fine else '候选')]

    frame = video.Frame(900, tmp_path/'f_0000900.jpg')
    frame.path.write_bytes(b'test')
    monkeypatch.setattr(provider, 'get_provider', lambda service: lambda stats, check: Engine())
    monkeypatch.setattr(video, 'sample', lambda *args: ([frame], []))
    doc = audit.run(tmp_path, meta, dict(format='mp4',width=320,height=180,duration_ms=1000),
                    lambda **kw:None, lambda:None)
    assert calls == [(False,True),(True,True),(True,False)]
    row, = doc['results']
    assert row['status']==('detected' if checked=='detected' else 'uncertain')
    assert row['confidence_level']==expected and '原帧判断' in row['reason']
    assert row['image_match']==dict(status='detected',confidence_level=match,reason='带图精查')
    assert row['segments'][0]['evidence_frame_ids']==[frame.id]
    assert row['segments'][0]['frame_check']['status']==checked
    assert 'assessment' not in row['segments'][0]


def test_reel_reuse_after_interrupted_capture(client, monkeypatch):
    from backend.app import reel
    attempts = []

    def capture(source, folder, fps, update, check):
        attempts.append((source, fps))
        if len(attempts)==1:
            raise video.Problem('播放器已切换')
        path=folder/'video.mp4'
        path.write_bytes(clip())
        info=video.probe(path)
        return dict(info, source='reel', source_duration_ms=info['duration_ms'], capture_seconds=1)

    monkeypatch.setattr(reel,'capture',capture)

    def submit(code, name):
        meta=dict(source_url='https://instagram.com/reel/'+code+'/?share=abc',
                  landmarks=[dict(id='test',name=name)])
        return JOBS+'/'+client.post(JOBS,data={'metadata':json.dumps(meta)}).json()['job_id']

    failed=submit('Unique01','七十二奇楼')
    assert wait(client,failed)['status']=='failed'
    assert client.get(failed).json()['available_reel'] is None
    good=submit('Unique01','黄龙洞')
    original=wait(client,good)
    assert original['status']=='completed'
    assert client.get(failed).json()['available_reel']['reused_from']==original['job_id']
    retry=client.post(failed+'/retry').json()
    result=wait(client,JOBS+'/'+retry['job_id'])
    assert result['status']=='completed' and result['media']['reused']
    assert result['metadata']['landmarks'][0]['name']=='七十二奇楼'
    assert result['media']['capture_seconds']==0
    fresh=wait(client,submit('Unique01','芙蓉镇'))
    assert fresh['media']['reused'] and len(attempts)==2
    assert client.get(failed).json()['status']=='failed'
    assert wait(client,submit('Unique02','其他'))['status']=='completed'
    assert len(attempts)==3


@pytest.mark.parametrize('reason',['low_fps','missing','damaged','local_upload'])
def test_reject_incompatible_reel_copy(client,monkeypatch,reason):
    from backend.app import reel
    store=app.state.store
    content=clip()
    source='https://www.instagram.com/reel/Example01/'
    doc=wait(client,JOBS+'/'+create(client,dict(**META,source_url=source),content=content).json()['job_id'])
    path=cfg.DATA/doc['job_id']/'video.mp4'
    if reason!='local_upload':
        doc['media'].update(source='reel',source_duration_ms=doc['media']['duration_ms'])
    if reason=='low_fps':
        doc['media']['fps']=10
    if reason=='missing':
        path.unlink()
    if reason=='damaged':
        path.write_bytes(b'X'*len(content))
    store.save(doc)
    assert store.matching_reel(source,10) is None


def test_original_summary_uses_landmark_level_confidence(tmp_path):
    from backend.app import audit
    from backend.app.schemas import Finding
    frames=[]
    for ms, level in [(100,'high'), (200,'medium'), (900,'high')]:
        frame = video.Frame(ms, tmp_path/f'f_{ms:07d}.jpg')
        frame.path.write_bytes(b'test')
        frames.append((frame, Finding(landmark_id='a', status='detected',
                       confidence_level=level, frame_ids=[frame.id], reason='画面特征')))
    dest=tmp_path/'evidence'
    dest.mkdir()
    target=Landmark(id='a',name='楼')
    result=audit.summarize(target,frames,frames,{100,900},True,100,dest)
    assert result['confidence_level']=='medium'
    assert len(result['segments'])==2 and all('match_confidence' not in s for s in result['segments'])
    assert audit.summarize(target,frames,frames,{100,900},False,100,dest)['status']=='uncertain'


def test_qwen_invalid_url_diagnostics():
    photo = Landmark(id='a',name='test',online_photos=[dict(url='https://cdn.example.org/a.jpg')]).online_photos[0]
    rid = '00000000-1111-2222-3333-444444444444'
    res = httpx.Response(400,json={'request_id':rid,'error':{
        'code':'invalid_parameter_error',
        'message':'InternalError.Algo.InvalidParameter: The provided URL does not appear to be valid. secret-text'}})
    detail = provider.qwen_rejection(res,[photo])
    assert '补图复审' in detail and 'HTTP 400' in detail and rid in detail
    assert '密钥' not in detail and 'secret-text' not in detail and photo.url not in detail
    assert '网络图片' not in provider.qwen_rejection(res,[])
    assert '密钥无效' in provider.qwen_rejection(httpx.Response(401,text='invalid'),[photo])


def test_social_search_separates_photos_and_posts(client, monkeypatch):
    monkeypatch.setattr(cfg, 'PROVIDER', 'qwen')
    monkeypatch.setattr(cfg, 'ENV_KEYS', {'DASHSCOPE_API_KEY':'ali-test'})
    dy = 'https://www.douyin.com/video/1234567890123456789'
    xhs = 'https://www.xiaohongshu.com/explore/1234567890abcdef12345678'
    urls = [dy, dy.replace('www.', 'm.').replace('/video/', '/share/video/'),
            xhs+'?tracking=xyz', 'https://www.douyin.com.evil.com/video/1234567890123456789',
            'https://example.com/?target='+dy, xhs+'/other']
    image = 'https://ak-d.tripcdn.com/images/example.jpg'
    photos = [dict(index=i, url=u, title='张家界 72 奇樓') for i,u in enumerate([dy, xhs, image])]
    def response(url, json, **kwargs):
        assert {tool['type'] for tool in json['tools']} == {'web_search_image', 'web_search'}
        assert all(t in json['input'] for t in ('张家界 七十二奇楼 夜景', 'site:douyin.com', 'site:xiaohongshu.com'))
        return httpx.Response(200, json=dict(output=[
            dict(type='web_search_call',status='completed',action=dict(sources=[dict(url=u) for u in urls])),
            dict(type='web_search_image_call',status='completed',output=photos),
            dict(type='message',content=[dict(text='[0,1,2] https://www.douyin.com/video/1111111111111111111')])]))
    monkeypatch.setattr(httpx, 'post', response)
    query = dict(name='七十二奇楼', angle='夜景', source='social')
    result = client.post(API+'/references/search',json=query).json()
    assert result['photos'] == [dict(title='张家界 72 奇樓',url=image,recommended=True)]
    assert result['posts'] == dict(douyin=[dy],xiaohongshu=[xhs])
    photos.clear()
    posts_only = client.post(API+'/references/search',json=query).json()
    assert posts_only['photos'] == [] and posts_only['posts'] == result['posts']
    assert client.post(API+'/references/search',json=dict(query,source='unknown')).status_code == 422


@pytest.mark.parametrize('source', ['general', 'social'])
def test_image_search_relevance_and_batch_indexes(source):
    from backend.app import online
    query = online.Query(name='七十二奇楼', source=source)
    def batch(titles):
        return dict(type='web_search_image_call',status='completed',output=[
            dict(index=i, title=t, url=f'https://example.com/{t}.jpg') for i,t in enumerate(titles)])
    data = dict(output=[batch(['证书','张家界七十二奇楼夜景','山脉徒步']),
                        batch(['张家界72奇楼店酒店','九千岁','72奇樓游记','张家界七十二奇楼正门']),
                        dict(type='message', content=[dict(text='[0,1,2]')])])
    photos = online.extract(data,query)['photos']
    assert [(p['title'],p['recommended']) for p in photos] == [
        ('72奇樓游记',True),('张家界七十二奇楼正门',False),('张家界七十二奇楼夜景',False)]
    assert online.extract(dict(output=[batch(['山景','会议记录'])]),query)['photos']==[]
    assert online.search_location(query.name,'')=='张家界'
    assert online.search_location(query.name,'其他城市')=='其他城市'
    assert online.search_location('黄龙洞','')==''


def test_supplement_only_same_place_completed_and_manual():
    from backend.app import online
    def job(location, status, number):
        return dict(status=status,provider='qwen',metadata=dict(landmarks=[dict(
            name='72奇楼',location=location,online_photos=[dict(
                title='游客打卡七十二奇楼',url=f'https://example.com/{number}.jpg')])]))
    result = dict(photos=[])
    online.supplement(result, online.Query(name='七十二奇楼'), [
        job('别处','completed',1), job('张家界','failed',2),
        job('','completed',3), job('张家界','completed',3)])
    picture, = result['photos']
    assert picture['previous'] and not picture['recommended'] and picture['url'].endswith('/3.jpg')
