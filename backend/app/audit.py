from collections import defaultdict
import hashlib
import shutil
import time

from . import config as cfg
from . import provider, video
from .schemas import Landmark
from .video import Problem, Limit

BATCH = 12


class Cancelled(Exception):
    pass


def batches(frames):
    """Deduplicate identical JPEGs within each batch, restoring all timestamps afterwards."""
    for i in range(0, len(frames), BATCH):
        chunk = frames[i:i+BATCH]
        seen, copies = {}, defaultdict(list)
        for frame in chunk:
            digest = hashlib.sha256(frame.path.read_bytes()).digest()
            first = seen.setdefault(digest, frame)
            copies[first.id].append(frame)
        yield chunk, list(seen.values()), copies


def segments(matches, step, dest):
    groups = []
    for frame, row in sorted(matches, key=lambda pair: pair[0].ms):
        if not groups or frame.ms - groups[-1][-1][0].ms > step * 1.6:
            groups.append([])
        groups[-1].append((frame, row))
    for group in groups:
        ids = []
        for index in sorted({0, len(group)//2, len(group)-1}):
            frame = group[index][0]
            shutil.copyfile(frame.path, dest / frame.path.name)
            ids.append(frame.id)
        yield dict(start_ms=group[0][0].ms, end_ms=group[-1][0].ms,
                   boundary_is_estimate=True, evidence_frame_ids=ids, reason=group[0][1].reason)


def summarize(target, initial, verified, windows, complete, step, dest):
    candidates = [(f, r) for f, r in initial if f and r.status != 'not_detected']
    positive = [(f, r) for f, r in verified if f and r.status == 'detected'
                and any(abs(f.ms - ms) <= 350 for ms in windows)]
    extra = [(f, r) for f, r in verified if f and r.status != 'not_detected']
    uncertain = any(r.status == 'uncertain' for _, r in initial + verified)
    matches = positive
    if complete and positive:
        status = 'detected'
        confidence = 'high' if all(r.confidence_level == 'high' for _, r in positive) else 'medium'
        reason = positive[0][1].reason
    elif complete and not candidates and not uncertain and not extra:
        status, confidence = 'not_detected', 'medium'
        reason = '在本次采样范围内未找到可靠的实景证据，不能排除短暂露出。'
    else:
        status, confidence = 'uncertain', 'low'
        reason = '审核覆盖不完整，请人工核对。' if not complete else '初筛与精查未能一致确认，请核对疑似画面。'
        if uncertain:
            reason += next(r.reason for _, r in initial + verified if r.status == 'uncertain')
        if not matches:
            matches = extra or candidates
            if not extra:
                step *= 2
    return dict(landmark_id=target.id, status=status, confidence_level=confidence, reason=reason,
                segments=list(segments(matches, step, dest)), review=None)


def verify_evidence(results, meta, dest, engine, check):
    """Check online-assisted hits using only their actual evidence frames."""
    by_id = {t.id: t for t in meta.landmarks}
    for row in results:
        target = by_id[row['landmark_id']]
        if not target.online_photos or row['status'] != 'detected' or 'image_match' in row:
            continue
        bare = Landmark(id=target.id, name=target.name, location=target.location)
        row['image_match'] = {k:row[k] for k in ('status','confidence_level','reason')}
        confirmed = []
        for segment in row['segments']:
            check()
            frames = [video.Frame(int(fid[2:]), dest / (fid+'.jpg'))
                      for fid in segment['evidence_frame_ids']]
            verdict, = engine.analyze([bare], frames, dest, True)
            segment['frame_check'] = verdict.model_dump()
            if verdict.status == 'detected':
                confirmed.append(verdict)
        if confirmed:
            row['reason'] = '带图比对和原帧核验均支持该景点。' + confirmed[0].reason
            if any(r.confidence_level != 'high' for r in confirmed):
                row['confidence_level'] = 'medium'
        else:
            row.update(status='uncertain', confidence_level='low',
                       reason='带图比对提示命中，但单看证据帧未能确认。' + row['segments'][0]['frame_check']['reason'])


def run(folder, meta, info, update, check):
    start = time.monotonic()
    fps = meta.sampling_fps
    service = meta.provider or cfg.PROVIDER
    stats = provider.usage(service)
    coverage = dict(duration_ms=info['duration_ms'], sampling_fps=fps, sampled_frames=0,
                    analyzed_frames=0, verified_frames=0, is_complete=False, missing_intervals=[])
    warnings = [f'{l.name} 未提供参考图，可能误识别。' for l in meta.landmarks if not l.reference_ids and not l.online_photos]
    if service == 'mock':
        warnings.insert(0, '模拟模式仅测试流程，结果不可用于审核。')
    search = defaultdict(set)
    initial, verified = defaultdict(list), defaultdict(list)
    work, dest = folder / 'work', folder / 'evidence'
    dest.mkdir(exist_ok=True)
    media = folder / ('video.' + info['format'])
    state, error = 'completed', None
    try:
        engine = provider.get_provider(service)(stats, check)
        update(status='preprocessing', progress=8 if info.get('source') == 'reel' else 3)
        frames, gaps = video.sample(media, work / 'base', fps, info, check)
        coverage.update(duration_ms=info['duration_ms'], sampled_frames=len(frames), missing_intervals=gaps)
        if gaps:
            warnings.append('源视频存在时间戳间隔或损坏帧，部分区间采样不足。')
        if min(info['width'], info['height']) < 144:
            warnings.append('源视频分辨率过低，无法可靠判定。')
            state = 'partial'
        for fine, records in [(False, initial), (True, verified)]:
            if fine:
                windows = set().union(*search.values())
                if not windows:
                    break
                update(status='verifying', progress=65, coverage=coverage)
                frames, _ = video.sample(media, work / 'fine', fps * 2, info, check, windows)
                if len(frames) + coverage['sampled_frames'] > cfg.MAX_FRAMES:
                    raise Limit('精查将超过总帧数上限，已暂停。请调整 MAX_FRAMES 后重试')
            else:
                update(status='analyzing', progress=10, coverage=coverage, media=info)
            count = 0
            stage_start = time.monotonic()
            for chunk, unique, copies in batches(frames):
                check()
                rows = engine.analyze(meta.landmarks, unique, folder / 'refs', fine)
                check()
                for row in rows:
                    items = [(f, row) for key in set(row.frame_ids) for f in copies[key]]
                    if not fine and row.status != 'not_detected':
                        # Rescan the batch when there is no explicit citation. It is not evidence.
                        search[row.landmark_id].update([f.ms for f, _ in items] or [f.ms for f in chunk])
                    records[row.landmark_id].extend(items or [(None, row)])
                count += len(chunk)
                coverage['verified_frames' if fine else 'analyzed_frames'] = count
                progress = (65 + 32 * count / len(frames)) if fine else (10 + 54 * count / len(frames))
                done = (count + BATCH - 1) // BATCH
                total = (len(frames) + BATCH - 1) // BATCH
                remaining = (time.monotonic() - stage_start) * (total - done) / done
                update(progress=int(progress), coverage=coverage, usage=stats,
                       elapsed_seconds=round(time.monotonic() - start, 2),
                       stage_eta_seconds=round(remaining), stage_batches=[done, total])
        if gaps:
            state = 'partial'
    except Problem as exc:
        error = str(exc)
        warnings.append(error)
        state = 'paused' if isinstance(exc, Limit) else ('partial' if coverage['analyzed_frames'] else 'failed')
    check()
    if coverage['analyzed_frames'] < coverage['sampled_frames']:
        coverage['missing_intervals'].append([frames[coverage['analyzed_frames']].ms, coverage['duration_ms']])
    coverage['is_complete'] = state == 'completed'
    results = [summarize(t, initial[t.id], verified[t.id], search[t.id], coverage['is_complete'], 500 // fps, dest)
               for t in meta.landmarks]
    if state == 'completed' and service == 'qwen' and any(t.online_photos for t in meta.landmarks):
        update(progress=98, stage_eta_seconds=0, stage_batches=None)
        try:
            verify_evidence(results, meta, dest, engine, check)
        except Problem as exc:
            state = 'paused' if isinstance(exc, Limit) else 'partial'
            coverage['is_complete'] = False
            error = '原帧核验未完成。' + str(exc)
            warnings.append(error)
            for row, target in zip(results, meta.landmarks):
                if target.online_photos and row['status'] == 'detected':
                    row.update(status='uncertain',confidence_level='low',reason=error)
    return dict(status=state, progress=100 if state == 'completed' else None, error=error, usage=stats,
                elapsed_seconds=round(time.monotonic() - start, 2), warnings=warnings, coverage=coverage,
                results=results)
