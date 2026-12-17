"""Connection settings. Held in memory only."""

import ssl
from dataclasses import dataclass
from pathlib import Path

import httpx
from pydantic import SecretStr

from .errors import InvalidSettings


@dataclass(frozen=True)
class Connection:
    url: str
    api_key: SecretStr
    verify_tls: bool = True
    ca_file: Path | None = None
    timeout: float = 30

    def __post_init__(self):
        object.__setattr__(self, "url", _clean_url(self.url))
        key = self.api_key.get_secret_value()
        # Anything else could break out of the header, or be echoed in a library's error.
        if not key or not all(c.isascii() and (c.isalnum() or c in "-_.") for c in key):
            raise InvalidSettings("The API key is empty or contains unexpected characters.")
        if not 0 < self.timeout <= 600:
            raise InvalidSettings("The timeout must be between 0 and 600 seconds.")
        if self.ca_file and not self.verify_tls:
            raise InvalidSettings("Choose a CA file or skipping certificate checks, not both.")

    def tls(self) -> ssl.SSLContext | bool:
        if not self.ca_file:
            return self.verify_tls
        try:
            return ssl.create_default_context(cafile=str(self.ca_file))
        except OSError:  # includes ssl.SSLError
            raise InvalidSettings(f"Could not read certificates from {self.ca_file}.") from None


def _clean_url(text: str) -> str:
    # The text is never repeated in an error, because it could contain a password.
    try:
        url = httpx.URL(text.strip())
    except httpx.InvalidURL:
        raise InvalidSettings("The server address is not a valid URL.") from None
    if url.scheme not in ("http", "https") or not url.host:
        raise InvalidSettings("The server address must look like http://jellyfin.local:8096")
    if url.userinfo:
        raise InvalidSettings("Leave the username and password out of the server address.")
    if url.query or url.fragment:
        raise InvalidSettings("Use only the server address, without anything after ? or #.")
    return str(url).rstrip("/")
