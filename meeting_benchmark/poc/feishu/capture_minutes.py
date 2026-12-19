"""Capture the configured Feishu Minute in an ignored local POC directory."""

import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
from pathlib import Path
import shutil
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request

from .__main__ import PROJECT_ROOT, resource_valid
from .client import API_BASE, ConfigError, OPENER, Response, authenticate, read_env, result


DATA_ROOT = PROJECT_ROOT / 'poc' / 'test_data' / 'feishu_minutes'
DOWNLOAD_DOMAINS = ('feishu.cn', 'larkoffice.com', 'larksuite.com', 'bytecdn.cn', 'volces.com', 'volccdn.com')


def open_response(request: Request, *, timeout: int = 30):
    try:
        return OPENER.open(request, timeout=timeout)
    except HTTPError as error:
        return error


def read_response(request: Request) -> tuple[int, str, bytes]:
    with open_response(request) as response:
        return response.getcode(), response.headers.get_content_type(), response.read()


def decode_object(raw: bytes) -> dict | None:
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return payload if isinstance(payload, dict) else None


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def trusted_download(url: str) -> bool:
    parsed = urlsplit(url)
    host = parsed.hostname or ''
    return (parsed.scheme == 'https' and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443)
            and any(host == domain or host.endswith('.' + domain) for domain in DOWNLOAD_DOMAINS))


def download_media(url: str, directory: Path) -> dict:
    for _ in range(5):
        if not trusted_download(url):
            return {'status': 'failed', 'reason': '下载主机不在已确认的飞书及其 CDN 域名范围'}
        # The media URL authorizes this request. Do not forward the application bearer token.
        with open_response(Request(url, method='GET'), timeout=60) as response:
            status = response.getcode()
            if status in (301, 302, 303, 307, 308) and response.headers.get('Location'):
                url = urljoin(url, response.headers['Location'])
                continue
            mime = response.headers.get_content_type()
            if status != 200 or not (mime.startswith(('audio/', 'video/')) or mime == 'application/octet-stream'):
                return {'status': 'failed', 'http_status': status, 'content_type': mime}
            first = response.read(64)
            if not first:
                return {'status': 'failed', 'http_status': status, 'reason': '下载响应为空'}
            if first[4:8] == b'ftyp':
                suffix = '.m4a' if mime == 'audio/mp4' else '.mp4'
            else:
                suffix = {'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'video/webm': '.webm'}.get(mime, '.bin')
            target = directory / ('recording' + suffix)
            partial = target.with_suffix(target.suffix + '.part')
            try:
                with partial.open('wb') as file:
                    file.write(first)
                    shutil.copyfileobj(response, file)
                size = partial.stat().st_size
                expected_size = response.headers.get('Content-Length', '')
                if expected_size.isdecimal() and size != int(expected_size):
                    return {'status': 'failed', 'http_status': status, 'reason': '下载长度与响应头不一致'}
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
            return {'status': 'success', 'http_status': status, 'content_type': mime,
                    'file': target.name, 'bytes': size}
    return {'status': 'failed', 'reason': '下载重定向超过 POC 上限'}


def capture(env_path: Path) -> dict:
    config = read_env(env_path)
    minute_token = config.get('FEISHU_MINUTE_TOKEN', '')
    if not resource_valid('FEISHU_MINUTE_TOKEN', minute_token):
        raise ConfigError('FEISHU_MINUTE_TOKEN 缺失或格式无效')
    if not config.get('FEISHU_APP_ID') or not config.get('FEISHU_APP_SECRET'):
        raise ConfigError('本地应用凭证配置不完整')
    token, auth = authenticate(config['FEISHU_APP_ID'], config['FEISHU_APP_SECRET'])
    now = datetime.now(timezone.utc)
    evidence = {'run_at_utc': now.isoformat(timespec='seconds'), 'apis': {'tenant_auth': auth}}
    if not token:
        return evidence

    directory = DATA_ROOT / now.strftime('%Y%m%dT%H%M%S%fZ')
    directory.mkdir(parents=True, exist_ok=False)
    evidence['directory'] = directory.relative_to(PROJECT_ROOT).as_posix()
    url = API_BASE + '/minutes/v1/minutes/' + quote(minute_token, safe='')
    headers = {'Authorization': 'Bearer ' + token}
    probes = (
        ('minute_basic', 'minute_basic.json', ''),
        ('minute_artifacts', 'minute_artifacts.json', '/artifacts'),
        ('minute_transcript_txt', 'transcript.txt', '/transcript?' + urlencode({
            'file_format': 'txt', 'need_speaker': 'true', 'need_timestamp': 'true',
        })),
        ('minute_transcript_srt', 'transcript.srt', '/transcript?' + urlencode({
            'file_format': 'srt', 'need_speaker': 'true', 'need_timestamp': 'true',
        })),
        ('minute_media', 'minute_media.json', '/media'),
    )
    for name, filename, suffix in probes:
        try:
            status, mime, raw = read_response(Request(url + suffix, headers=headers, method='GET'))
        except (URLError, OSError, HTTPException) as error:
            evidence['apis'][name] = {'status': 'failed', 'reason': type(error).__name__}
            continue
        payload = decode_object(raw)
        is_transcript = name.startswith('minute_transcript_')
        file_ok = is_transcript and status == 200 and bool(raw) and payload is None and mime in {
            'application/octet-stream', 'application/force-download', 'application/x-subrip',
            'text/plain', 'text/srt', 'text/vtt',
        }
        info = result(Response(status, payload, file_sample=file_ok), expect_file=is_transcript)
        info['content_type'] = mime
        evidence['apis'][name] = info
        if any(secret.encode('utf-8') in raw for secret in (token, config['FEISHU_APP_SECRET'])):
            info.update(status='failed', reason='响应包含应用凭证，未保存')
            continue
        if name == 'minute_media' and payload is not None:
            data = payload.get('data')
            download_url = data.get('download_url') if isinstance(data, dict) else None
            if isinstance(data, dict) and 'download_url' in data:
                data['download_url'] = '[redacted]'
                write_json(directory / filename, payload)
            else:
                (directory / filename).write_bytes(raw)
            info['file'] = filename
            if info['status'] != 'success' or not isinstance(download_url, str) or not download_url:
                evidence['apis']['media_download'] = {'status': 'not_verified', 'reason': '未收到可用的下载链接'}
                continue
            try:
                evidence['apis']['media_download'] = download_media(download_url, directory)
            except (URLError, OSError, HTTPException, ValueError) as error:
                evidence['apis']['media_download'] = {'status': 'failed', 'reason': type(error).__name__}
        elif file_ok or payload is not None:
            if is_transcript and not file_ok:
                filename += '.error.json'
            (directory / filename).write_bytes(raw)
            info.update(file=filename, bytes=len(raw))

    write_json(directory / 'capture_manifest.json', evidence)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=PROJECT_ROOT / '.env')
    try:
        evidence = capture(parser.parse_args().env_file)
    except ConfigError as error:
        print(str(error))
        return 1
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    return int(any(row['status'] != 'success' for row in evidence['apis'].values()))


if __name__ == '__main__':
    raise SystemExit(main())
