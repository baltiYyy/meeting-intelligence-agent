"""Small HTTP client for the Feishu API probe. Never serialize raw responses."""

from dataclasses import dataclass, field
from http.client import HTTPException
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


AUTH_URL = 'https://accounts.feishu.cn/oauth/v3/token'
API_BASE = 'https://open.feishu.cn/open-apis'
EXPECTED_SCOPES = frozenset({
    'minutes:minutes.artifacts:read',
    'minutes:minutes.basic:read',
    'minutes:minutes.media:export',
    'minutes:minutes.transcript:export',
    'task:task:read',
    'task:task:writeonly',
    'vc:meeting.meetingevent:read',
    'calendar:calendar.event:read',
})
ENV_KEYS = {
    'FEISHU_APP_ID', 'FEISHU_APP_SECRET', 'FEISHU_MINUTE_TOKEN',
    'FEISHU_MEETING_ID', 'FEISHU_CALENDAR_ID', 'FEISHU_TASK_GUID',
}
VISIBLE_FIELDS = frozenset('''
    code msg access_token expires_in token_type scope error error_description data
    items has_more page_token sync_token task guid completed_at due timestamp is_all_day
    summary description members creator id role type title owner start_time end_time duration
    start_ms stop_ms minute_chapters todo_items todos speakers cover thumbnail url download_url
    meeting status topic note_id related_artifacts events event_id organizer_calendar_id
    error_code missing_scopes permission_violations subject action
'''.split())
ERROR_REASONS = {
    20001: 'OAuth 请求参数不合法',
    20002: '飞书拒绝应用凭证',
    20009: '应用未安装到对应租户',
    20048: '飞书未找到对应应用',
    20050: '飞书 OAuth 服务异常',
    2091005: '妙记资源访问被拒绝',
    1470403: '任务资源访问被拒绝',
    99991663: '飞书拒绝访问凭证',
    99991672: '飞书拒绝访问权限，需核对生效 Scope',
}
OAUTH_ERROR_TYPES = {
    'invalid_request', 'invalid_client', 'unauthorized_client', 'unsupported_grant_type',
    'invalid_scope', 'server_error', 'temporarily_unavailable',
}


class ConfigError(ValueError):
    """A configuration error whose message contains only known field names."""


def read_env(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except FileNotFoundError:
        raise ConfigError('未找到指定的 .env 文件') from None
    except (OSError, UnicodeError):
        raise ConfigError('无法读取指定的 UTF-8 .env 文件') from None

    config = {}
    for line in lines:
        match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*)$', line)
        if not match or match[1] not in ENV_KEYS:
            continue
        key, value = match.groups()
        if key in config:
            raise ConfigError(f'.env 重复配置 {key}')
        if value.startswith(('"', "'")):
            quoted = re.fullmatch(r'(["\'])(.*?)\1\s*(?:#.*)?', value)
            if not quoted:
                raise ConfigError(f'.env 引号不配对或格式无效于 {key}')
            value = quoted[2]
        else:
            value = re.split(r'(?:^|\s+)#', value, maxsplit=1)[0].strip()
        config[key] = value
    return config


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())
MAX_JSON_BYTES = 2 * 1024 * 1024


@dataclass
class Response:
    http_status: int | None = None
    payload: dict | None = field(default=None, repr=False)
    file_sample: bool = False
    problem: str | None = None

    @property
    def code(self) -> int | None:
        value = (self.payload or {}).get('code')
        return value if type(value) is int else None

    @property
    def ok(self) -> bool:
        return bool(self.http_status == 200 and (self.code == 0 or self.file_sample))


def request(req: Request, *, expect_file: bool = False) -> Response:
    try:
        connection = OPENER.open(req, timeout=15)
    except HTTPError as error:
        connection = error
    except (URLError, TimeoutError, OSError, HTTPException) as error:
        reason = error.reason if isinstance(error, URLError) else error
        return Response(problem=f'未收到 HTTP 响应（{type(reason).__name__}）')

    with connection:
        status = connection.getcode()
        content_type = connection.headers.get_content_type()
        try:
            if expect_file and status == 200 and content_type in {
                'application/octet-stream', 'application/force-download', 'application/x-subrip',
                'text/plain', 'text/srt', 'text/vtt',
            }:
                # Keep only whether the file stream has a byte. Do not persist transcript content.
                return Response(status, file_sample=bool(connection.read(1)))
            raw = connection.read(MAX_JSON_BYTES + 1)
        except (OSError, HTTPException):
            return Response(status, problem='未能完整读取响应')
    if len(raw) > MAX_JSON_BYTES:
        return Response(status, problem='响应超过 POC 的 JSON 体积上限')
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        return Response(status, problem='响应不是可解析的 JSON 对象')
    if not isinstance(body, dict):
        return Response(status, problem='响应根节点不是 JSON 对象')
    return Response(status, payload=body)


def describe(value, depth: int = 0):
    """Whitelist field names and output types, never server-provided string values."""
    if value is None:
        return 'null'
    if depth >= 4:
        return type(value).__name__
    if isinstance(value, dict):
        known = {k: describe(v, depth + 1) for k, v in value.items() if k in VISIBLE_FIELDS}
        if len(value) != len(known):
            known['other_fields_count'] = len(value) - len(known)
        return known
    if isinstance(value, list):
        return {'count': len(value), **({'first_item_shape': describe(value[0], depth + 1)} if value else {})}
    return type(value).__name__


def result(response: Response, *, expect_file: bool = False) -> dict:
    ok = response.ok and (not expect_file or response.file_sample)
    body = response.payload or {}
    # Match known provider phrases in memory. Raw error text can contain resource identifiers.
    policy_markers = ('access denied by access control policy', 'access denied due to platform policy')
    policy_denied = any(isinstance(body.get(key), str) and body[key].lower().startswith(policy_markers)
                        for key in ('msg', 'error_description'))
    if ok:
        reason = None
    elif response.problem:
        reason = response.problem
    elif policy_denied:
        reason = '飞书响应说明访问控制策略拒绝该请求'
    elif body.get('error') == 'invalid_scope':
        reason = '飞书 OAuth 返回 invalid_scope，具体限制需由平台确认'
    elif response.code in ERROR_REASONS:
        reason = ERROR_REASONS[response.code]
    elif response.http_status != 200:
        reason = 'HTTP 请求未成功'
    elif response.code not in (None, 0):
        reason = '飞书返回未分类的业务错误，按业务状态码核对文档'
    else:
        reason = '响应缺少成功状态码或预期文件流'
    shape = '文件流（仅检查非空）' if response.file_sample else describe(response.payload)
    return {
        'status': 'success' if ok else 'failed', 'http_status': response.http_status,
        'feishu_code': response.code, 'response_shape': shape, 'reason': reason,
    }


def authenticate(app_id: str, app_secret: str) -> tuple[str | None, dict]:
    encoded = json.dumps({'grant_type': 'client_credentials', 'client_id': app_id, 'client_secret': app_secret})
    response = request(Request(AUTH_URL, data=encoded.encode('utf-8'), headers={
        'Accept': 'application/json', 'Content-Type': 'application/json',
    }, method='POST'))
    observation = result(response)
    body = response.payload or {}
    if not response.ok:
        error_type = body.get('error')
        if isinstance(error_type, str) and error_type in OAUTH_ERROR_TYPES:
            observation['oauth_error_type'] = error_type
        return None, observation
    token = body.get('access_token')
    validity = body.get('expires_in')
    token_valid = isinstance(token, str) and bool(re.fullmatch(r'[!-~]+', token))
    if not token_valid or type(validity) is not int or validity <= 0 or body.get('token_type') != 'Bearer':
        observation.update(status='failed', reason='OAuth 响应缺少有效的 Bearer 凭证或有效期')
        return None, observation
    observation['expires_in_seconds'] = validity
    scopes = body.get('scope')
    if isinstance(scopes, str) or 'scope' not in body:
        active = set(scopes.split()) if isinstance(scopes, str) else set()
        observation['expected_scopes_active'] = sorted(EXPECTED_SCOPES & active)
        observation['expected_scopes_missing'] = sorted(EXPECTED_SCOPES - active)
        observation['other_active_scope_count'] = len(active - EXPECTED_SCOPES)
    return token, observation


def probe_get(token: str, path: str, params: dict, *, expect_file: bool = False) -> dict:
    url = API_BASE + path
    if params:
        url += '?' + urlencode(params)
    response = request(Request(url, headers={
        'Accept': '*/*' if expect_file else 'application/json',
        'Authorization': 'Bearer ' + token,
    }, method='GET'), expect_file=expect_file)
    observation = result(response, expect_file=expect_file)
    data = (response.payload or {}).get('data')
    if isinstance(data, dict) and type(data.get('has_more')) is bool:
        observation['has_more'] = data['has_more']
    return observation
