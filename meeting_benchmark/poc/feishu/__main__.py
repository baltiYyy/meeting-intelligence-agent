"""Run one auth request and the explicitly configured read-only Feishu probes."""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import quote

from .client import ConfigError, authenticate, probe_get, read_env


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Probe:
    name: str
    path: str
    resource_key: str | None = None
    params: dict = field(default_factory=dict)
    expect_file: bool = False


PROBES = (
    Probe('task_list', '/task/v2/tasks', params={'page_size': 10}),
    Probe('task_get', '/task/v2/tasks/{}', 'FEISHU_TASK_GUID'),
    Probe('minute_basic', '/minutes/v1/minutes/{}', 'FEISHU_MINUTE_TOKEN'),
    Probe('minute_artifacts', '/minutes/v1/minutes/{}/artifacts', 'FEISHU_MINUTE_TOKEN'),
    Probe('minute_media', '/minutes/v1/minutes/{}/media', 'FEISHU_MINUTE_TOKEN'),
    Probe('minute_transcript', '/minutes/v1/minutes/{}/transcript', 'FEISHU_MINUTE_TOKEN',
          {'file_format': 'txt', 'need_speaker': 'true', 'need_timestamp': 'true'}, expect_file=True),
    Probe('meeting_get', '/vc/v1/meetings/{}', 'FEISHU_MEETING_ID'),
    Probe('calendar_events', '/calendar/v4/calendars/{}/events', 'FEISHU_CALENDAR_ID', {'page_size': 10}),
)


def skipped(status: str, reason: str) -> dict:
    return {'status': status, 'http_status': None, 'feishu_code': None, 'response_shape': None, 'reason': reason}


def resource_valid(key: str, value: str) -> bool:
    if key == 'FEISHU_MINUTE_TOKEN':
        return bool(re.fullmatch(r'[A-Za-z0-9]{24}', value))
    if key == 'FEISHU_MEETING_ID':
        return bool(re.fullmatch(r'[0-9]{1,64}', value))
    return value not in ('.', '..') and bool(re.fullmatch(r'[A-Za-z0-9_@.+-]{1,256}', value))


def run(env_path: Path) -> dict:
    evidence = {'run_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'apis': {}}
    apis = evidence['apis']
    token = None
    try:
        config = read_env(env_path)
    except ConfigError as error:
        config = {}
        apis['tenant_auth'] = skipped('not_verified', str(error))
    else:
        missing = [key for key in ('FEISHU_APP_ID', 'FEISHU_APP_SECRET') if not config.get(key)]
        if missing:
            apis['tenant_auth'] = skipped('not_verified', '缺少本地配置 ' + ', '.join(missing))
        else:
            token, apis['tenant_auth'] = authenticate(config['FEISHU_APP_ID'], config['FEISHU_APP_SECRET'])

    for probe in PROBES:
        path = probe.path
        if probe.resource_key:
            resource = config.get(probe.resource_key, '')
            if not resource:
                apis[probe.name] = skipped('missing_resource', '未填写 ' + probe.resource_key)
                continue
            if not resource_valid(probe.resource_key, resource):
                apis[probe.name] = skipped('not_verified', probe.resource_key + ' 格式无效')
                continue
            path = path.format(quote(resource, safe=''))
        if not token:
            apis[probe.name] = skipped('not_verified', '应用身份认证未成功，未发送该请求')
            continue
        params = dict(probe.params)
        if probe.name == 'calendar_events':
            now = int(time.time())
            params.update(start_time=now, end_time=now + 7 * 24 * 3600)
        apis[probe.name] = probe_get(token, path, params, expect_file=probe.expect_file)

    for name in ('task_create', 'task_update'):
        apis[name] = skipped('not_verified', '本轮仅验证认证与只读请求')
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=PROJECT_ROOT / '.env', help='本地 UTF-8 .env 路径')
    evidence = run(parser.parse_args().env_file)
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    apis = evidence['apis']
    required = ('tenant_auth', 'task_list')
    return int(any(apis[key]['status'] != 'success' for key in required)
               or any(api['status'] == 'failed' for api in apis.values()))


if __name__ == '__main__':
    raise SystemExit(main())
