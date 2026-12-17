import asyncio
import json
import logging
import traceback

import pytest
from pydantic import SecretStr

from conftest import KEY, LOG, FakeJellyfin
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


@pytest.mark.parametrize("path", ["/System/Info/Public", LOG])
def test_a_redirect_is_never_followed(jellyfin, path):
    other = FakeJellyfin()
    try:
        jellyfin.override[path] = (302, {"Location": other.url + path}, b"")
        with pytest.raises(errors.Redirected):
            check(jellyfin.url)
        assert other.requests == []
    finally:
        other.close()


def test_cookies_are_not_sent_back(jellyfin):
    info = json.dumps(jellyfin.info).encode()
    jellyfin.override["/System/Info/Public"] = (200, {"Set-Cookie": "track=me; Path=/"}, info)
    check(jellyfin.url)
    assert len(jellyfin.headers) == 3
    assert not any("cookie" in (name.lower() for name in sent) for sent in jellyfin.headers)


def test_a_server_under_a_path(jellyfin):
    jellyfin.override["/media/System/Info/Public"] = (200, {}, json.dumps(jellyfin.info).encode())
    page = {"Items": [], "TotalRecordCount": 0}
    jellyfin.override["/media" + LOG] = (200, {}, json.dumps(page).encode())
    check(jellyfin.url + "/media/")
    assert [path for _, path, *_ in jellyfin.requests] == ["/media/System/Info/Public", "/media" + LOG]


def test_unreadable_version(jellyfin):
    jellyfin.info["Version"] = "nightly"
    with pytest.raises(errors.InvalidResponse, match="version"):
        check(jellyfin.url)
    assert [auth for *_, auth in jellyfin.requests] == [None]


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
    "http://host:hunter2", "http://hunter2@host", "http://host/#hunter2", "http://host/?", "http://host/#",
    "http://good.host\\@hunter2", "http://good.host\\.hunter2", "http://ho st",
    "http://host/a\tb", "http://host/\nhunter2", "http://host\x00",
    "http://[::1", "javascript:alert(1)", "file:///etc/passwd", ""])
def test_bad_addresses(url):
    with pytest.raises(errors.InvalidSettings) as caught:
        Connection(url, SecretStr(KEY))
    assert "hunter2" not in str(caught.value)


@pytest.mark.parametrize("url, cleaned", [
    (" http://host:8096/ ", "http://host:8096"), ("https://host/jellyfin//", "https://host/jellyfin"),
    ("http://192.168.1.20:8096", "http://192.168.1.20:8096"),
    ("http://[fd00::1]:8096", "http://[fd00::1]:8096")])
def test_good_addresses(url, cleaned):
    assert Connection(url, SecretStr(KEY)).url == cleaned


@pytest.mark.parametrize("settings", [
    {"timeout": 0}, {"timeout": -1}, {"timeout": 601}, {"timeout": float("nan")},
    {"ca_file": "ca.pem", "verify_tls": False}])
def test_bad_settings(settings):
    with pytest.raises(errors.InvalidSettings):
        Connection("https://host", SecretStr(KEY), **settings)


@pytest.mark.parametrize("key", ["", 'a"b', "a\r\nb", "a b", "é"])
def test_bad_keys(key):
    with pytest.raises(errors.InvalidSettings):
        Connection("http://host", SecretStr(key))


def test_bad_ca_file(tmp_path):
    with pytest.raises(errors.InvalidSettings):
        Connection("https://host", SecretStr(KEY), ca_file=tmp_path / "missing.pem").tls()
