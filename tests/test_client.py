import asyncio
import logging
import traceback

import pytest
from pydantic import SecretStr

from conftest import KEY, LOG
from fin_ale import errors
from fin_ale.activity_log import ActivityLogSource
from fin_ale.config import Connection
from fin_ale.jellyfin import JellyfinClient


def check(url, key=KEY, **settings):
    async def run():
        async with JellyfinClient(Connection(url, SecretStr(key), **settings)) as client:
            info = await client.check_server()
            await ActivityLogSource(client).check_access()
            return info
    return asyncio.run(run())


def test_connects_and_sends_the_key_only_after_identifying_the_server(jellyfin):
    assert check(jellyfin.url + "/").Version == "12.4.0"
    assert [(method, path) for method, path, _, _ in jellyfin.requests] == [
        ("GET", "/System/Info/Public"), ("GET", LOG), ("GET", LOG)]
    assert jellyfin.requests[0][3] is None
    assert all(KEY not in str(query) for _, _, query, _ in jellyfin.requests)


def test_wrong_key(jellyfin):
    with pytest.raises(errors.InvalidApiKey):
        check(jellyfin.url, "wrong")


@pytest.mark.parametrize("status, error", [
    (403, errors.NotAdmin), (500, errors.ServerFailure), (503, errors.ServerFailure),
    (302, errors.Redirected)])
def test_error_statuses(jellyfin, status, error):
    jellyfin.override[LOG] = (status, {"Location": "http://127.0.0.1:1/"}, b"private details")
    with pytest.raises(error) as caught:
        check(jellyfin.url)
    assert "private details" not in str(caught.value)


@pytest.mark.parametrize("answer", [
    (200, {}, b"<html>a router</html>"), (404, {}, b""),
    (200, {}, b'{"ServerName": "x", "Version": "4.8.0.0"}'),
    (200, {}, b'{"ProductName": "Other", "Version": "12.4.0"}')])
def test_not_jellyfin_never_receives_the_key(jellyfin, answer):
    jellyfin.override["/System/Info/Public"] = answer
    with pytest.raises(errors.NotJellyfin):
        check(jellyfin.url)
    assert [auth for *_, auth in jellyfin.requests] == [None]


@pytest.mark.parametrize("version, supported", [
    ("10.8.13", False), ("10.9.0", True), ("10.11.11", True), ("12.4.0", True)])
def test_version_check(jellyfin, version, supported):
    jellyfin.info["Version"] = version
    if supported:
        check(jellyfin.url)
    else:
        with pytest.raises(errors.UnsupportedVersion, match="10.9 or later.*runs 10.8"):
            check(jellyfin.url)


def test_timeout(jellyfin):
    jellyfin.slow = True
    with pytest.raises(errors.ServerTimeout):
        check(jellyfin.url, timeout=0.2)


def test_unreachable(jellyfin):
    jellyfin.close()
    with pytest.raises(errors.ServerUnreachable):
        check(jellyfin.url)


def test_certificate_checks(secure_jellyfin, authority, tmp_path):
    ca = tmp_path / "ca.pem"
    authority.cert_pem.write_to_path(ca)
    with pytest.raises(errors.CertificateProblem, match="isn't trusted"):
        check(secure_jellyfin.url)
    assert secure_jellyfin.requests == []
    check(secure_jellyfin.url, ca_file=ca)
    check(secure_jellyfin.url, verify_tls=False)


def test_https_to_a_plain_http_port(jellyfin):
    with pytest.raises(errors.CertificateProblem, match="http://"):
        check(jellyfin.url.replace("http:", "https:"))


def test_proxy_settings_are_ignored(jellyfin, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    check(jellyfin.url)


def test_key_is_not_logged_or_shown(jellyfin, caplog):
    caplog.set_level(logging.DEBUG)
    assert KEY not in repr(Connection(jellyfin.url, SecretStr(KEY)))
    check(jellyfin.url)
    jellyfin.override[LOG] = (500, {}, KEY.encode())
    with pytest.raises(errors.ServerFailure) as failed:
        check(jellyfin.url)
    jellyfin.close()
    with pytest.raises(errors.ServerUnreachable) as unreachable:
        check(jellyfin.url)
    assert unreachable.value.__context__ is None
    shown = caplog.text + "".join(
        "".join(traceback.format_exception(e.value)) for e in (failed, unreachable))
    assert KEY not in shown


@pytest.mark.parametrize("url", [
    "jellyfin.local:8096", "ftp://x", "http://", "http://me:hunter2@host", "http://host/?a=hunter2",
    "http://host:hunter2"])
def test_bad_addresses(url):
    with pytest.raises(errors.InvalidSettings) as caught:
        Connection(url, SecretStr(KEY))
    assert "hunter2" not in str(caught.value)


@pytest.mark.parametrize("key", ["", 'a"b', "a\r\nb", "a b", "é"])
def test_bad_keys(key):
    with pytest.raises(errors.InvalidSettings):
        Connection("http://host", SecretStr(key))


def test_bad_ca_file(tmp_path):
    with pytest.raises(errors.InvalidSettings):
        Connection("https://host", SecretStr(KEY), ca_file=tmp_path / "missing.pem").tls()
