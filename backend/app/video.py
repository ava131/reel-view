"""Decode local containers only. All timestamps are relative to the first displayed PTS."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import av
from PIL import Image, ImageOps
from . import config as cfg


class Problem(Exception):
    """Safe to display to the user."""


class Limit(Problem):
    pass


@dataclass(frozen=True)
class Frame:
    ms: int
    path: Path

    @property
    def id(self):
        return self.path.stem


def reference(raw: bytes, dest: Path):
    try:
        with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as im:
            if im.width * im.height > 20_000_000 or getattr(im, 'is_animated', False):
                raise Problem('请选择不超过 2000 万像素的静态参考图')
            im.thumbnail((768, 768))
            ImageOps.exif_transpose(im).convert('RGB').save(dest, 'JPEG', quality=87)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise Problem('参考图无法读取，请使用 JPEG、PNG 或 WebP') from exc


def _format(file):
    head = file.read(512)
    file.seek(0)
    if head[4:8] == b'ftyp' and head[8:12] != b'qt  ':
        return 'mp4'
    if head[:4] == b'\x1aE\xdf\xa3' and b'webm' in head:
        return 'webm'
    raise Problem('文件内容不是有效的 MP4 或 WebM')


def dimensions(w, h):
    if min(w, h) < 1 or max(w, h) > 8192 or w * h > 9_000_000:
        raise Problem('视频尺寸无效或超过 900 万像素')


def probe(path: Path):
    try:
        with path.open('rb') as f:
            fmt = _format(f)
            if path.suffix != '.' + fmt:
                raise Problem('视频扩展名与文件内容不符')
            with av.open(f, format=fmt) as container:
                stream = container.streams.video[0]
                dimensions(stream.width, stream.height)
                duration = float(stream.duration * stream.time_base) if stream.duration else (
                    (container.duration or 0) / av.time_base)
                if duration > cfg.MAX_SECONDS:
                    raise Problem(f'视频时长超过 {cfg.MAX_SECONDS} 秒')
                frame = next(container.decode(stream))
                w, h = frame.width, frame.height
                if frame.rotation % 180:
                    w, h = h, w
                return dict(duration_ms=round(duration * 1000), width=w, height=h,
                            fps=round(float(stream.average_rate or 0), 3), format=fmt,
                            size_bytes=path.stat().st_size)
    except (av.FFmpegError, IndexError, ValueError, StopIteration, OverflowError) as exc:
        raise Problem('视频解码失败，请检查视频轨道或重新导出') from exc


def sample(path, dest, fps, info, check, windows=None):
    """Keep first frame at each grid crossing, plus exact candidates on a second pass."""
    fine = windows is not None
    dest.mkdir(parents=True, exist_ok=True)
    frames, gaps = [], []
    first = previous = None
    step = 1000 // fps
    next_at = tail = 0
    try:
        with path.open('rb') as f, av.open(f, format=_format(f)) as container:
            for index, frame in enumerate(container.decode(video=0)):
                check()
                if index > cfg.MAX_SECONDS * 240:
                    raise Problem('源视频帧数过多，请先转换为常规帧率')
                if frame.pts is None:
                    raise Problem('解码帧缺少显示时间戳，无法核实证据位置')
                pts = frame.pts * frame.time_base
                if first is None:
                    first = pts
                ms = round((pts - first) * 1000)
                if ms >= cfg.MAX_SECONDS * 1000:
                    raise Problem(f'视频时长超过 {cfg.MAX_SECONDS} 秒')
                if previous is not None:
                    if ms < previous:
                        raise Problem('视频时间戳顺序异常')
                    if ms - previous > step * 1.6:
                        gaps.append([previous + step, ms])
                previous = ms
                tail = ms + round(float((frame.duration or 0) * frame.time_base) * 1000)
                if frame.is_corrupt:
                    gaps.append([ms, ms + step])
                    continue
                if ms < next_at and not (fine and ms in windows):
                    continue
                next_at = (ms // step + 1) * step
                if fine and not any(abs(ms - t) <= 350 for t in windows):
                    continue
                dimensions(frame.width, frame.height)
                if len(frames) >= cfg.MAX_FRAMES:
                    raise Limit('达到抽帧上限，已暂停。调整 MAX_FRAMES 后重试')
                item = Frame(ms, dest / f'f_{ms:07d}.jpg')
                edge = 1600 if fine else 960
                ratio = min(1, edge / max(frame.width, frame.height))
                image = frame.reformat(width=max(1, round(frame.width * ratio)),
                                       height=max(1, round(frame.height * ratio)),
                                       format='rgb24').to_image()
                if frame.rotation:
                    image = image.rotate(frame.rotation, expand=True)
                image.save(item.path, quality=92 if fine else 86)
                frames.append(item)
    except (av.FFmpegError, ValueError, OverflowError) as exc:
        raise Problem('视频中途解码失败，请检查原文件') from exc
    if not frames:
        raise Problem('未能提取可用的视频帧')
    if not fine:
        if tail > cfg.MAX_SECONDS * 1000 + 1:
            raise Problem('视频超过配置时长上限')
        if tail == previous:
            tail += round(1000 / (info['fps'] or fps))
        duration = max(tail, info['duration_ms'])
        info['duration_ms'] = duration
        if duration - previous > step * 1.6:
            gaps.append([previous + step, duration])
    return frames, gaps
