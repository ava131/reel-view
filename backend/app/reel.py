"""Read public Reel playback samples and make a silent, seekable local review copy."""
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import av
from PIL import Image
from . import config as cfg, video
from .video import Problem

PLAYER = Path(__file__).with_name('player.cjs')


def canonical(source):
    try:
        url = urlsplit(source)
        match = re.fullmatch(r'/(?:[\w.]+/)?(?:reel|reels|p)/([a-zA-Z0-9_-]{5,40})/?', url.path)
        if url.scheme != 'https' or url.netloc.lower() not in (
                'www.instagram.com', 'instagram.com', 'm.instagram.com') or not match:
            raise ValueError
    except ValueError:
        raise Problem('请填写完整的 Instagram Reel 链接，或选择本地视频') from None
    code = match.group(1)
    return code, f'https://www.instagram.com/reel/{code}/'


def encode(directory, target, duration, rate, check):
    count = (duration * rate + 999) // 1000
    with av.open(str(target), 'w', format='mp4') as output:
        stream = output.add_stream('libx264', rate=rate)
        stream.pix_fmt = 'yuv420p'
        stream.options = {'preset': 'veryfast', 'crf': '16'}
        for n in range(count):
            check()
            with Image.open(directory / f'{n}.jpg', formats=['JPEG']) as im:
                video.dimensions(im.width, im.height)
                if n == 0:
                    stream.width = im.width // 2 * 2
                    stream.height = im.height // 2 * 2
                if abs(im.width-stream.width)>1 or abs(im.height-stream.height)>1:
                    raise Problem('播放器画幅发生变化，请重试')
                frame = av.VideoFrame.from_image(im.crop((0, 0, stream.width, stream.height)))
                frame.pts = n
                output.mux(stream.encode(frame))
        output.mux(stream.encode())
    if target.stat().st_size > cfg.MAX_VIDEO_MB * 1024**2:
        raise Problem('播放副本超出大小限制')


def capture(source, folder, fps, update, check):
    code, _ = canonical(source)
    directory = folder / 'work' / 'reel'
    directory.mkdir(parents=True)
    started = time.monotonic()
    rate = fps * 2
    command = ['node', str(PLAYER), code, str(directory), str(rate),
               str(cfg.MAX_SECONDS), str(cfg.MAX_VIDEO_MB * 4 * 1024**2)]
    env = {k:v for k,v in os.environ.items() if k in
           ('HOME','PATH','LANG','TMPDIR','HTTPS_PROXY','https_proxy','SystemRoot','LOCALAPPDATA')}
    try:
        with (directory / 'events').open('w') as out, (directory / 'events').open() as events:
            proc = subprocess.Popen(command, env=env, stdout=out, stderr=subprocess.DEVNULL)
            info = {}
            try:
                while True:
                    check()
                    if time.monotonic()-started > 90+cfg.MAX_SECONDS*3:
                        raise Problem('读取公开播放器超时')
                    done = proc.poll() is not None
                    for line in events:
                        event = json.loads(line)
                        if 'error' in event:
                            raise Problem(event['error'])
                        info.update(event)
                        if 'ms' in event:
                            update(capture_ms=event['ms'], capture_duration=info['duration'],
                                   progress=1+int(6*event['ms']/info['duration']))
                    if done:
                        break
                    time.sleep(.2)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        if proc.returncode or not info.get('complete'):
            raise Problem('公开播放未完成，请检查 Chrome、Node.js 与项目依赖')
        if not 0 < info['duration'] <= cfg.MAX_SECONDS * 1000:
            raise Problem('视频时长超出限制')
        target = directory / 'preview.mp4'
        encode(directory, target, info['duration'], rate, check)
        media = video.probe(target)
        target.replace(folder / 'video.mp4')
        return dict(media, source='reel', source_duration_ms=info['duration'],
                    capture_seconds=round(time.monotonic()-started, 2))
    except (OSError, ValueError, av.FFmpegError) as exc:
        raise Problem('读取 Reel 失败，请检查 Node.js、Chrome 和视频画面') from exc
