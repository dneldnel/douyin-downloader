from pathlib import Path
from unittest import mock

import pytest

import single_video_asr
from single_video_asr import fetch_aweme, load_cookie, require_nonempty_file, resolve_aweme_id


def test_load_cookie_from_mapping(tmp_path: Path) -> None:
    config = tmp_path / "config.yml"
    config.write_text("cookies:\n  msToken: abc\n  ttwid: xyz\n", encoding="utf-8")
    assert load_cookie(config) == "msToken=abc; ttwid=xyz"


def test_load_cookie_requires_cookie(tmp_path: Path) -> None:
    config = tmp_path / "config.yml"
    config.write_text("link: []\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="CONFIG_COOKIE_NOT_FOUND"):
        load_cookie(config)


def test_resolve_aweme_id_rejects_non_douyin_link() -> None:
    with pytest.raises(RuntimeError, match="DOUYIN_LINK_INVALID"):
        resolve_aweme_id("https://example.com/video/123", {})


def test_require_nonempty_file(tmp_path: Path) -> None:
    output = tmp_path / "output.txt"
    output.write_text("text", encoding="utf-8")
    require_nonempty_file(output, "OUTPUT_MISSING")

    output.write_text("", encoding="utf-8")
    with pytest.raises(RuntimeError, match="OUTPUT_MISSING"):
        require_nonempty_file(output, "OUTPUT_MISSING")


def test_fetch_aweme_requires_uifid() -> None:
    headers = single_video_asr.request_headers("ttwid=abc")
    with pytest.raises(RuntimeError, match="AWEME_DETAIL_UIFID_MISSING"):
        fetch_aweme("123", headers)


def test_fetch_aweme_reports_argus_http_403(monkeypatch) -> None:
    headers = single_video_asr.request_headers("UIFID=test_uifid")
    fake_resp = mock.Mock(
        ok=False,
        status_code=403,
        text="Blocked by ArgusSecurityPlugin Sign Invalid",
    )
    monkeypatch.setattr(single_video_asr.requests, "get", lambda *a, **kw: fake_resp)
    with pytest.raises(RuntimeError, match="AWEME_DETAIL_HTTP_ERROR.*403.*ArgusSecurityPlugin"):
        fetch_aweme("123", headers)
