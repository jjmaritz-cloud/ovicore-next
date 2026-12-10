"""V1.3A: encrypted configuration only. Never performs network requests."""
import ipaddress
import json
import os
import re
from urllib.parse import urlsplit
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator, field_validator
from typing import Literal

HOST = re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')
PATH = re.compile(r'[/A-Za-z0-9._~-]*\Z')

class ConfigError(ValueError):
    pass

class ConfigUnavailable(RuntimeError):
    pass

class SecureConfig(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, hide_input_in_errors=True)
    endpoint: str = Field(min_length=1, max_length=2048)
    auth_type: Literal['none', 'bearer', 'api_key', 'basic', 'oauth_client']
    secret: SecretStr | None = None
    username: SecretStr | None = None
    api_key_header: Literal['X-API-Key', 'API-Key'] | None = None

    client_id: str | None = None

    @field_validator('endpoint', mode='before')
    @classmethod
    def trim_endpoint(cls, value):
        # Accept accidental outer ASCII spaces only; controls and embedded spaces remain invalid.
        return value.strip(' ') if isinstance(value, str) else value

    @model_validator(mode='after')
    def validate_credentials(self):
        secret = self.secret.get_secret_value() if self.secret else ''
        username = self.username.get_secret_value() if self.username else ''
        # Restrict to printable ASCII; avoid header injection and ambiguous whitespace.
        for v in (secret, username):
            if len(v) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in v):
                raise ValueError('Invalid credential format')
        if self.auth_type == 'oauth_client':
            if not secret or self.username is not None or self.api_key_header is not None:
                raise ValueError('Invalid OAuth credentials')
            guid = r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
            if not self.client_id or not re.fullmatch(guid, self.client_id) or not re.fullmatch(r'https://login\.microsoftonline\.com/'+guid+r'/oauth2/v2\.0/token', self.endpoint):
                raise ValueError('Microsoft tenant and client GUIDs required')
            return self
        if self.client_id is not None:
            raise ValueError('Unexpected OAuth fields')
        if self.auth_type == 'none':
            if self.secret is not None or self.username is not None or self.api_key_header is not None:
                raise ValueError('Unexpected credentials')
        elif not secret:
            raise ValueError('Credential required')
        elif self.auth_type == 'basic':
            if not username or ':' in username or self.api_key_header is not None:
                raise ValueError('Invalid basic authentication settings')
        elif self.auth_type == 'api_key':
            if not self.api_key_header or self.username is not None:
                raise ValueError('Invalid API key settings')
        elif self.username is not None or self.api_key_header is not None:
            raise ValueError('Unexpected authentication fields')
        return self


def validated_host(endpoint: str) -> str:
    """Syntactic HTTPS policy + operator exact-host allowlist. Not DNS validation."""
    try:
        if any(ord(c) < 33 or ord(c) > 126 for c in endpoint) or any(c in endpoint for c in '\\?#@%'):
            raise ValueError()
        u = urlsplit(endpoint)
        host = u.hostname or ''
        if (u.scheme != 'https' or not HOST.fullmatch(host) or u.netloc.lower() not in {host, host + ':443'}
            or not PATH.fullmatch(u.path) or any(p in {'.', '..'} for p in u.path.split('/'))):
            raise ValueError()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError()
    except ValueError:
        raise ConfigError('Use an HTTPS DNS hostname, standard port 443 and a simple path without query or credentials.') from None
    allowed = {h.strip().lower() for h in os.getenv('OVICORE_INTEGRATION_ALLOWED_HOSTS', '').split(',') if h.strip()}
    if not allowed:
        raise ConfigUnavailable('Integration endpoint allowlist is not configured.')
    if host not in allowed:
        raise ConfigError('Endpoint hostname is not approved by the deployment administrator.')
    return host


def cipher():
    try:
        return Fernet(os.environ['OVICORE_INTEGRATION_ENCRYPTION_KEY'].encode('ascii'))
    except (KeyError, ValueError, UnicodeError):
        raise ConfigUnavailable('Integration encryption key is missing or invalid.') from None


def seal(config: SecureConfig, company_id: int, connection_id: int) -> tuple[str, str]:
    host = validated_host(config.endpoint)
    payload = {'version': 1, 'company_id': company_id, 'connection_id': connection_id,
               'endpoint': config.endpoint, 'auth_type': config.auth_type,
               'secret': config.secret.get_secret_value() if config.secret else None,
               'username': config.username.get_secret_value() if config.username else None,
               'api_key_header': config.api_key_header}
    if config.client_id is not None:
        payload['client_id'] = config.client_id
    return host, cipher().encrypt(json.dumps(payload, separators=(',', ':')).encode()).decode('ascii')


def unseal(token: str, company_id: int, connection_id: int) -> SecureConfig:
    """Internal only, for future connector execution; never return to the browser."""
    try:
        payload = json.loads(cipher().decrypt(token.encode('ascii')))
        if payload.pop('version') != 1 or payload.pop('company_id') != company_id or payload.pop('connection_id') != connection_id:
            raise ValueError()
        result = SecureConfig.model_validate(payload)
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError):
        raise ConfigError('Stored configuration cannot be verified.') from None
    validated_host(result.endpoint)  # Recheck current policy before future use.
    return result
