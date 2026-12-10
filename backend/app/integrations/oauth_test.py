"""Microsoft Entra token-only diagnostic. Never returns or stores a token."""
import concurrent.futures
import http.client
import json
import threading
import time
from urllib.parse import urlencode, urlsplit
from .secure_config import validated_host
from .live_test import PinnedHTTPS, public_addresses, ProbeError, _POOL, _SLOTS, TIMEOUT, MAX_BODY

SCOPE = 'https://api.businesscentral.dynamics.com/.default'


def _token_test(config):
    start = time.monotonic()
    if config.auth_type != 'oauth_client':
        raise ProbeError('OAuth configuration required.')
    host = validated_host(config.endpoint)
    if host != 'login.microsoftonline.com':
        raise ProbeError('Unexpected OAuth host.')
    ip = public_addresses(host)[0]
    remaining = TIMEOUT - (time.monotonic()-start)
    if remaining <= 0:
        raise ProbeError('Authentication test timed out.')
    conn = PinnedHTTPS(host, ip)
    expired = threading.Event()
    active = [None]
    response = None
    def abort():
        import socket
        expired.set()
        sock = active[0] or conn.sock
        if sock is not None:
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
    timer = threading.Timer(remaining, abort)
    timer.daemon = True
    timer.start()
    try:
        conn.connect()
        active[0] = conn.sock
        if expired.is_set(): raise ProbeError('Authentication test timed out.')
        body = urlencode({'grant_type':'client_credentials','client_id':config.client_id,'client_secret':config.secret.get_secret_value(),'scope':SCOPE}).encode('ascii')
        conn.request('POST', urlsplit(config.endpoint).path, body=body, headers={'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json','Accept-Encoding':'identity','Connection':'close'})
        response = conn.getresponse()
        status = response.status
        def result(ok, message):
            return {'ok':ok,'http_status':status,'elapsed_ms':round((time.monotonic()-start)*1000),'message':message}
        if status != 200:
            return result(False,'Microsoft authentication rejected or unavailable; no token retained.')
        if response.getheader('Content-Encoding','identity').lower() != 'identity' or response.getheader('Content-Type','').split(';')[0].strip().lower() != 'application/json':
            return result(False,'Unexpected authentication response format.')
        raw = bytearray()
        while len(raw) <= MAX_BODY:
            if expired.is_set(): raise ProbeError('Authentication test timed out.')
            chunk = response.read1(min(8192,MAX_BODY+1-len(raw)))
            if not chunk: break
            raw.extend(chunk)
        if len(raw)>MAX_BODY: return result(False,'Authentication response exceeds limit.')
        try: data = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError): return result(False,'Invalid authentication response.')
        if expired.is_set(): raise ProbeError('Authentication test timed out.')
        if not isinstance(data,dict) or not isinstance(data.get('access_token'),str) or not data['access_token'] or str(data.get('token_type','')).lower()!='bearer' or type(data.get('expires_in')) is not int or data['expires_in']<=0:
            return result(False,'Authentication response did not contain a usable token.')
        return result(True,'Microsoft issued an access token. Token discarded; Business Central API access not tested.')
    finally:
        timer.cancel()
        if response is not None: response.close()
        conn.close()


def run_oauth_test(config):
    if not _SLOTS.acquire(blocking=False): raise ProbeError('Authentication testing is busy; try again later.')
    try: future = _POOL.submit(_token_test,config)
    except BaseException:
        _SLOTS.release()
        raise
    future.add_done_callback(lambda _: _SLOTS.release())
    try: return future.result(timeout=TIMEOUT+1)
    except (concurrent.futures.TimeoutError, OSError, http.client.HTTPException, ValueError):
        raise ProbeError('Authentication test failed; verify deployment policy, DNS, TLS and availability.') from None
