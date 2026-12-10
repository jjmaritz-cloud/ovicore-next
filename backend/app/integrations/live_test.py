"""Manual, read-only HTTPS probe; no raw response, credentials or imports persisted."""
import base64
import concurrent.futures
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit
from .secure_config import validated_host
from .field_discovery import discover_fields

MAX_BODY = 256 * 1024
TIMEOUT = 8
_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix='integration-probe')
_SLOTS = threading.BoundedSemaphore(2)

class ProbeError(ValueError):
    pass


def public_addresses(host):
    records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    addresses = []
    for family, _, _, _, sockaddr in records:
        ip = ipaddress.ip_address(sockaddr[0])
        # IPv4 only for the initial release; fail closed on unsafe DNS answers of either family.
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or getattr(ip, 'ipv4_mapped', None) or getattr(ip, 'scope_id', None):
            raise ProbeError('Endpoint DNS returned a prohibited address.')
        if family == socket.AF_INET:
            addresses.append(str(ip))
    if not addresses:
        raise ProbeError('No supported public IPv4 address returned by DNS.')
    return addresses


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, port=443, timeout=TIMEOUT, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        # Connect directly to the vetted numeric IPv4 address, never resolve the hostname again.
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect((self.ip, 443))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def auth_headers(config):
    if config.auth_type == 'oauth_client':
        raise ProbeError('OAuth is restricted to authentication diagnostics.')
    headers = {'Accept': 'application/json', 'Accept-Encoding': 'identity', 'Connection': 'close'}
    secret = config.secret.get_secret_value() if config.secret else ''
    if config.auth_type == 'bearer':
        headers['Authorization'] = 'Bearer ' + secret
    elif config.auth_type == 'basic':
        value = config.username.get_secret_value() + ':' + secret
        headers['Authorization'] = 'Basic ' + base64.b64encode(value.encode('ascii')).decode('ascii')
    elif config.auth_type == 'api_key':
        headers[config.api_key_header] = secret
    return headers


def shape(data):
    # Only structural counts, never vendor-controlled strings or values. Field discovery is deferred.
    if isinstance(data, list):
        return {'root_type': 'array', 'item_count': len(data), 'first_object_field_count': len(data[0]) if data and isinstance(data[0], dict) else None}
    if isinstance(data, dict):
        return {'root_type': 'object', 'field_count': len(data)}
    return {'root_type': 'scalar'}


def _probe(config, mapping=None, valid_sheds=None):
    start = time.monotonic()
    host = validated_host(config.endpoint)
    ip = public_addresses(host)[0]
    if time.monotonic() - start >= TIMEOUT:
        raise ProbeError('Connection test timed out.')
    conn = PinnedHTTPS(host, ip)
    # Close active socket at the wall-clock deadline, including slow response headers.
    expired = threading.Event()
    active_socket = [None]
    response = None
    def abort():
        expired.set()
        sock = active_socket[0] or conn.sock
        if sock is not None:
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
    timer = threading.Timer(max(0.01, TIMEOUT - (time.monotonic()-start)), abort)
    timer.daemon = True
    timer.start()
    try:
        conn.connect()
        active_socket[0] = conn.sock
        if expired.is_set(): raise ProbeError('Connection test timed out.')
        conn.request('GET', urlsplit(config.endpoint).path or '/', headers=auth_headers(config))
        response = conn.getresponse()
        status = response.status
        result = {'http_status': status, 'elapsed_ms': round((time.monotonic()-start)*1000), 'ok': False}
        if not 200 <= status < 300:
            return {**result, 'message': 'Redirect blocked.' if 300 <= status < 400 else 'Endpoint returned an unsuccessful HTTP status.'}
        if response.getheader('Content-Encoding', 'identity').lower() != 'identity':
            return {**result, 'message': 'Compressed responses are not supported.'}
        content_type = response.getheader('Content-Type', '').split(';')[0].strip().lower()
        if not (content_type == 'application/json' or content_type.endswith('+json')):
            return {**result, 'message': 'Endpoint did not return JSON.'}
        body = bytearray()
        while len(body) <= MAX_BODY:
            if expired.is_set(): raise ProbeError('Connection test timed out.')
            chunk = response.read1(min(8192, MAX_BODY + 1 - len(body)))
            if not chunk: break
            body.extend(chunk)
        if len(body) > MAX_BODY:
            return {**result, 'message': 'Response exceeds the 256 KiB preview limit.'}
        try:
            parsed = json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            return {**result, 'message': 'Endpoint returned invalid JSON.'}
        if expired.is_set(): raise ProbeError('Connection test timed out.')
        if mapping is not None:
            from .api_preview import preview_mapping
            return {**result, 'ok': True, 'elapsed_ms': round((time.monotonic()-start)*1000), 'message': 'Read-only mapping preview.', 'validation': preview_mapping(parsed, mapping, valid_sheds)}
        return {**result, 'ok': True, 'elapsed_ms': round((time.monotonic()-start)*1000), 'message': 'JSON response verified.', 'preview': {**shape(parsed), **discover_fields(parsed)}}
    finally:
        timer.cancel()
        if response is not None:
            response.close()
        conn.close()


def run_probe(config, mapping=None, valid_sheds=None):
    if not _SLOTS.acquire(blocking=False):
        raise ProbeError('Connection testing is busy; try again later.')
    try:
        future = _POOL.submit(_probe, config, mapping, valid_sheds)
    except BaseException:
        _SLOTS.release()
        raise
    future.add_done_callback(lambda _: _SLOTS.release())
    try:
        return future.result(timeout=TIMEOUT + 1)
    except concurrent.futures.TimeoutError:
        raise ProbeError('Connection test timed out.') from None
    except ProbeError:
        raise
    except (OSError, http.client.HTTPException, ValueError):
        raise ProbeError('Connection failed: verify DNS, TLS and endpoint availability.') from None
