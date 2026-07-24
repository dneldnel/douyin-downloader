import json

import pytest

from apiproxy.douyin import douyin as douyin_module
from apiproxy.douyin.douyin import Douyin


class Response:
    def __init__(self, payload: dict):
        self.text = json.dumps(payload)


def test_user_post_pagination_missing_aweme_list_fails(monkeypatch):
    responses = iter(
        [
            {"status_code": 0, "aweme_list": [], "has_more": 1, "max_cursor": 123},
            {"status_code": 0},
        ]
    )

    monkeypatch.setattr(
        douyin_module.requests,
        "get",
        lambda *args, **kwargs: Response(next(responses)),
    )

    with pytest.raises(RuntimeError, match="缺少 aweme_list"):
        Douyin(database=False).getUserInfo("sec_uid")


def test_user_post_respects_max_pages(monkeypatch):
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(args)
        return Response(
            {"status_code": 0, "aweme_list": [], "has_more": 1, "max_cursor": 123}
        )

    monkeypatch.setattr(douyin_module.requests, "get", fake_get)

    assert Douyin(database=False).getUserInfo("sec_uid", max_pages=1) == []
    assert len(calls) == 1
