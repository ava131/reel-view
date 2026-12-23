"""Run one audit without a server. Output belongs to the caller, outside managed storage."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
from pydantic import ValidationError
from .app import audit, config as cfg, provider, video
from .app.schemas import Metadata


def main():
    parser = argparse.ArgumentParser(description='审核单条视频，输出 JSON 与原帧截图')
    parser.add_argument('video', type=Path)
    parser.add_argument('--target', action='append', required=True, help='景点名称，可重复传入')
    parser.add_argument('--ref', action='append', default=[], metavar='N=FILE', help='参考图，N 从 1 开始')
    parser.add_argument('--fps', type=int, choices=[5, 10], default=5)
    parser.add_argument('--out', type=Path, required=True, help='新的输出目录')
    services = parser.add_mutually_exclusive_group()
    services.add_argument('--provider', choices=['gemini', 'qwen'], help='指定识别服务')
    services.add_argument('--mock', action='store_true', help='使用本地色块模拟，不调用云端服务')
    args = parser.parse_args()
    if args.provider:
        cfg.PROVIDER = args.provider
    if args.mock:
        cfg.PROVIDER = 'mock'
    try:
        provider.get_provider()
        if args.out.exists():
            parser.error('请指定尚不存在的输出目录')
        if not 0 < args.video.stat().st_size <= cfg.MAX_VIDEO_MB * 1024**2:
            parser.error('视频为空或超过大小限制')
        info = video.probe(args.video)
        targets = [dict(id=f'lm_{i+1}', name=name, reference_ids=[]) for i, name in enumerate(args.target)]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'refs').mkdir()
            for i, spec in enumerate(args.ref):
                num, _, filename = spec.partition('=')
                if not num.isdecimal() or not 1 <= int(num) <= len(targets) or not filename:
                    parser.error('参考图格式应为 --ref 1=photo.jpg')
                rid = f'ref_{i:032x}'
                path = Path(filename)
                if path.stat().st_size > 5242880:
                    parser.error('每张参考图上限 5 MB')
                video.reference(path.read_bytes(), folder / 'refs' / (rid + '.jpg'))
                targets[int(num)-1]['reference_ids'].append(rid)
            meta = Metadata(landmarks=targets, sampling_fps=args.fps)
            shutil.copyfile(args.video, folder / ('video.' + info['format']))
            result = audit.run(folder, meta, info, lambda **kw: None, lambda: None)
            result.update(metadata=meta.model_dump(), media=info, provider=cfg.PROVIDER,
                          model=cfg.model(cfg.PROVIDER))
            args.out.mkdir(mode=0o700, parents=True)
            shutil.copytree(folder / 'evidence', args.out / 'evidence')
            text = json.dumps(result, ensure_ascii=False, indent=2)
            (args.out / 'result.json').write_text(text, encoding='utf-8')
            print(text)
            return 0 if result['status'] == 'completed' else 1
    except (OSError, video.Problem, ValidationError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
