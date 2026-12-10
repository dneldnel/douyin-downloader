import re
from urllib.parse import parse_qs, urlparse

import pytest

from apiproxy.common.websign import (
    ArgusSecurityError,
    build_detail_url,
    raise_for_argus_block,
    sign_url,
    sign_url_if_available,
)


SAMPLE_URL = (
    "https://www.douyin.com/aweme/v1/web/aweme/post/"
    "?sec_user_id=test_uid&count=5&max_cursor=0&device_platform=webapp&aid=6383"
)


def test_sign_url_appends_uifid_timestamp_and_signature() -> None:
    signed = sign_url(SAMPLE_URL, {"UIFID": "test_uifid_value_123456"})
    query = parse_qs(urlparse(signed).query)
    assert query["uifid"] == ["test_uifid_value_123456"]
    assert re.fullmatch(r"\d{10}", query["timestamp"][0])
    assert re.fullmatch(r"[0-9a-f]{32}", query["x-secsdk-web-signature"][0])


def test_sign_url_if_available_skips_when_uifid_missing() -> None:
    assert sign_url_if_available(SAMPLE_URL, "ttwid=only_ttwid") == SAMPLE_URL


def test_build_detail_url_includes_abogus_and_websign() -> None:
    url = build_detail_url("7678194029432200361", "UIFID=test_uifid_value", require_uifid=True)
    query = parse_qs(urlparse(url).query)
    assert query["aweme_id"] == ["7678194029432200361"]
    assert len(query["a_bogus"][0]) > 100
    assert query["uifid"] == ["test_uifid_value"]
    assert re.fullmatch(r"[0-9a-f]{32}", query["x-secsdk-web-signature"][0])


def test_raise_for_argus_block_detects_403() -> None:
    class FakeResp:
        status_code = 403
        text = "Blocked by ArgusSecurityPlugin Uifid Not Found"

    with pytest.raises(ArgusSecurityError, match="ArgusSecurityPlugin"):
        raise_for_argus_block(FakeResp())
