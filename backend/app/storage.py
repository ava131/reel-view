import json
import queue
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

from . import audit, config as cfg, reel, video
from .schemas import Metadata
from .video import Problem

ACTIVE = {'queued', 'capturing', 'preprocessing', 'analyzing', 'verifying'}


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root):
        self.root = root
        root.mkdir(mode=0o700, exist_ok=True, parents=True)
        self.refs = root / 'uploads'
        self.refs.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.queue = queue.Queue()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.sql('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, doc TEXT NOT NULL)')
        for item in self.all():
            if item['status'] in ACTIVE:
                self.update(item['job_id'], status='failed', error='服务已中断，请手动重试')
            shutil.rmtree(self.root / item['job_id'] / 'work', ignore_errors=True)
        self.cleanup()

    def sql(self, statement, values=()):
        with self.lock, closing(sqlite3.connect(self.root / 'jobs.sqlite')) as db, db:
            db.execute('PRAGMA secure_delete=ON')
            return db.execute(statement, values).fetchall()

    def get(self, jid):
        rows = self.sql('SELECT doc FROM jobs WHERE id=?', (jid,))
        if not rows:
            raise KeyError(jid)
        return json.loads(rows[0][0])

    def all(self):
        return [json.loads(row[0]) for row in self.sql('SELECT doc FROM jobs ORDER BY rowid DESC')]

    def save(self, doc):
        self.sql('INSERT INTO jobs VALUES(?,?) ON CONFLICT(id) DO UPDATE SET doc=excluded.doc',
                 (doc['job_id'], json.dumps(doc, ensure_ascii=False)))

    def update(self, jid, **changes):
        with self.lock:
            doc = self.get(jid)
            doc.update(changes)
            self.save(doc)

    def matching_reel(self, source, fps):
        """Only completed public captures of this exact canonical post qualify."""
        with self.lock:
            for previous in self.all():
                media = previous['media']
                if (media.get('source') != 'reel' or media.get('format') != 'mp4' or
                        previous['metadata'].get('source_url') != source or
                        not media.get('source_duration_ms') or media.get('fps', 0) < 2 * fps):
                    continue
                path = self.root / previous['job_id'] / 'video.mp4'
                try:
                    if (not path.is_file() or path.stat().st_size != media.get('size_bytes') or
                            media['size_bytes'] > cfg.MAX_VIDEO_MB * 1024**2):
                        continue
                    info = video.probe(path)
                except (OSError, Problem):
                    continue
                if (info['fps'] >= 2 * fps and
                        abs(info['duration_ms'] - media['source_duration_ms']) <= 1000 / info['fps']):
                    return dict(info, source='reel', reused=True, capture_seconds=0,
                                source_duration_ms=media['source_duration_ms'], reused_from=previous['job_id'])

    def submit(self, folder, meta, info, filename, original=None):
        jid = 'job_' + uuid4().hex
        with self.lock:
            if info.get('source') == 'reel' and not info.get('format'):
                match = self.matching_reel(meta.source_url, meta.sampling_fps)
                if match:
                    shutil.copyfile(self.root / match['reused_from'] / 'video.mp4', folder / 'video.mp4')
                    info = match
            ids = {r for l in meta.landmarks for r in l.reference_ids}
            (folder / 'refs').mkdir()
            for ref in ids:
                source = (original / 'refs' if original else self.refs) / (ref + '.jpg')
                if not source.is_file():
                    raise Problem('参考图不存在或已使用，请重新上传')
                shutil.copyfile(source, folder / 'refs' / source.name)
            doc = dict(job_id=jid, filename=filename, metadata=meta.model_dump(), media=info,
                       provider=meta.provider, model=cfg.model(meta.provider),
                       status='queued', progress=0, created_at=now(), cancel_requested=False)
            folder.rename(self.root / jid)
            try:
                self.save(doc)
            except Exception:
                shutil.rmtree(self.root / jid)
                raise
            if not original:
                for ref in ids:
                    (self.refs / (ref + '.jpg')).unlink(missing_ok=True)
            self.queue.put(jid)
            return doc

    def cancel(self, jid):
        with self.lock:
            doc = self.get(jid)
            if doc['status'] in ACTIVE:
                doc['cancel_requested'] = True
                if doc['status'] == 'queued':
                    doc['status'] = 'cancelled'
                self.save(doc)
            return doc

    def delete(self, jid):
        with self.lock:
            if self.get(jid)['status'] in ACTIVE:
                raise Problem('任务进行中，请先取消并等待停止')
            folder = self.root / jid
            if folder.exists():
                shutil.rmtree(folder)
            self.sql('DELETE FROM jobs WHERE id=?', (jid,))

    def cleanup(self):
        cutoff = time.time() - cfg.DAYS * 86400
        with self.lock:
            for doc in self.all():
                if doc['status'] not in ACTIVE and datetime.fromisoformat(doc['created_at']).timestamp() < cutoff:
                    self.delete(doc['job_id'])
            for path in self.refs.glob('ref_*.jpg'):
                if path.stat().st_mtime < time.time() - 3600:
                    path.unlink(missing_ok=True)
            for path in self.root.glob('upload_*'):
                if path.stat().st_mtime < time.time() - 3600:
                    shutil.rmtree(path, ignore_errors=True)

    def worker(self):
        last = time.monotonic()
        while not self.stopping.is_set():
            if time.monotonic() - last >= 600:
                self.cleanup()
                last = time.monotonic()
            try:
                jid = self.queue.get(timeout=0.25)
            except queue.Empty:
                continue
            with self.lock:
                try:
                    doc = self.get(jid)
                except KeyError:
                    continue
                if doc['status'] != 'queued':
                    continue
                self.update(jid, status='preprocessing')
            self.process(jid, doc)

    def process(self, jid, doc):
        folder = self.root / jid
        last_check = 0

        def check():
            nonlocal last_check
            if self.stopping.is_set():
                raise audit.Cancelled()
            if time.monotonic() - last_check > 0.1:
                last_check = time.monotonic()
                if self.get(jid)['cancel_requested']:
                    raise audit.Cancelled()

        try:
            meta = Metadata(**doc['metadata'])
            info = doc['media']
            def update(**changes):
                self.update(jid, **changes)

            if info.get('source') == 'reel' and not info.get('format'):
                update(status='capturing', progress=1)
                info = reel.capture(meta.source_url, folder, meta.sampling_fps, update, check)
                update(media=info)
                check()
            result = audit.run(folder, meta, info, update, check)
            if info.get('source') == 'reel':
                result['elapsed_seconds'] = round(result['elapsed_seconds'] + info.get('capture_seconds', 0), 2)
        except Problem as exc:
            result = dict(status='failed', error=str(exc))
        except audit.Cancelled:
            result = dict(status='cancelled')
        except Exception:
            result = dict(status='failed', error='本地处理异常，请检查文件和可用磁盘空间后重试')
        finally:
            shutil.rmtree(folder / 'work', ignore_errors=True)
        with self.lock:
            if self.get(jid)['cancel_requested']:
                result = dict(status='cancelled')
            if result.get('progress') is None:
                result.pop('progress', None)
            self.update(jid, **result)
