from pathlib import Path

import pytest

from single_video_asr import load_cookie, require_nonempty_file, resolve_aweme_id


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
