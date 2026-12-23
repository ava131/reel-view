import os
import re
from pathlib import Path
from dotenv import load_dotenv, dotenv_values

ROOT = Path(__file__).resolve().parents[2]
KEY_NAMES = {'gemini': 'GEMINI_API_KEY', 'qwen': 'DASHSCOPE_API_KEY'}
ENV_KEYS = {k: os.environ.get(k) for k in KEY_NAMES.values()}
load_dotenv(ROOT / '.env')
DATA = Path(os.getenv('AUDIT_DATA', ROOT / 'data')).resolve()
PORT = int(os.getenv('PORT', '8765'))
PROVIDER = os.getenv('AUDIT_PROVIDER', 'gemini')
MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.1-flash-lite')
SEARCH_MODEL = os.getenv('QWEN_SEARCH_MODEL', 'qwen3.6-flash')
QWEN_MODEL = os.getenv('QWEN_MODEL', 'qwen3-vl-plus')
QWEN_BASE = os.getenv('QWEN_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode/v1').rstrip('/')
if not re.fullmatch(r'https://(?:dashscope(?:-intl|-us)?|[a-z0-9-]+\.[a-z0-9-]+\.maas)\.aliyuncs\.com/compatible-mode/v1', QWEN_BASE):
    raise ValueError('QWEN_BASE_URL 必须是阿里云百炼 HTTPS 兼容接口地址')
MAX_VIDEO_MB = int(os.getenv('MAX_VIDEO_MB', '100'))
MAX_SECONDS = int(os.getenv('MAX_SECONDS', '120'))
MAX_CALLS = int(os.getenv('MAX_CALLS', '160'))
MAX_FRAMES = int(os.getenv('MAX_FRAMES', '3700'))
DAYS = int(os.getenv('RETENTION_DAYS', '7'))
INPUT = float(os.getenv('INPUT_USD_PER_MILLION', '0'))
OUTPUT = float(os.getenv('OUTPUT_USD_PER_MILLION', '0'))
QWEN_INPUT = float(os.getenv('QWEN_INPUT_USD_PER_MILLION', '0'))
QWEN_OUTPUT = float(os.getenv('QWEN_OUTPUT_USD_PER_MILLION', '0'))
BUDGET = float(os.getenv('BUDGET_USD', '0'))
if PROVIDER not in ('gemini', 'qwen', 'mock') or not all(
        re.fullmatch(r'[A-Za-z0-9._-]+', model) for model in (MODEL, QWEN_MODEL, SEARCH_MODEL)):
    raise ValueError('请检查 AUDIT_PROVIDER、GEMINI_MODEL 和 QWEN_MODEL')
if min(DAYS, MAX_VIDEO_MB, MAX_SECONDS, MAX_CALLS, MAX_FRAMES) < 1:
    raise ValueError('留存与处理限制必须为正整数')
if min(INPUT, OUTPUT, QWEN_INPUT, QWEN_OUTPUT, BUDGET) < 0:
    raise ValueError('单价和预算不能为负数')


def providers():
    return ('mock',) if PROVIDER == 'mock' else ('gemini', 'qwen')


def model(name):
    return {'gemini': MODEL, 'qwen': QWEN_MODEL, 'mock': 'mock'}[name]


def prices(name):
    return {'gemini': (INPUT, OUTPUT), 'qwen': (QWEN_INPUT, QWEN_OUTPUT), 'mock': (0, 0)}[name]


def api_key(name=None):
    if (name or PROVIDER) == 'mock':
        return ''
    key = KEY_NAMES[name or PROVIDER]
    value = ENV_KEYS[key]
    if value is None:
        value = dotenv_values(ROOT / '.env').get(key)
    return (value or '').strip()
