from pathlib import Path

import pytest

from apiproxy.douyin.download import Download


def make_aweme() -> dict:
    return {
        "aweme_id": "123",
        "awemeType": 0,
        "create_time": "2026-01-01 00.00.00",
        "desc": "测试作品",
        "video": {
            "play_addr": {"url_list": ["https://example.com/video.mp4"]},
            "cover": {"url_list": ["https://example.com/cover.jpeg"]},
        },
        "music": {
            "title": "测试原声",
            "play_url": {"url_list": []},
        },
        "author": {"avatar": {"url_list": []}},
    }


def test_empty_music_url_list_does_not_raise_index_error(tmp_path: Path) -> None:
    downloader = Download(music=True, cover=True, avatar=False, resjson=True)
    downloaded = []

    def download_media(url: str, path: Path, desc: str) -> bool:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
        downloaded.append(url)
        return True

    downloader._download_media = download_media
    downloader.awemeDownload(make_aweme(), tmp_path)

    assert downloaded == [
        "https://example.com/video.mp4",
        "https://example.com/cover.jpeg",
    ]


def test_aweme_download_propagates_media_failure(tmp_path: Path) -> None:
    downloader = Download(music=True, cover=True, avatar=False, resjson=True)
    downloader._download_media = lambda url, path, desc: False

    with pytest.raises(Exception, match="视频下载失败"):
        downloader.awemeDownload(make_aweme(), tmp_path)


def test_aweme_download_rejects_missing_video_url(tmp_path: Path) -> None:
    downloader = Download(music=True, cover=True, avatar=False, resjson=True)
    aweme = make_aweme()
    aweme["video"]["play_addr"]["url_list"] = []

    with pytest.raises(Exception, match="视频下载地址缺失: aweme_id=123"):
        downloader.awemeDownload(aweme, tmp_path)


def test_user_download_raises_when_an_aweme_fails(tmp_path: Path) -> None:
    downloader = Download(music=True, cover=True, avatar=False, resjson=True)
    downloader.awemeDownload = lambda awemeDict, savePath: (_ for _ in ()).throw(
        RuntimeError("TEST_DOWNLOAD_FAILED")
    )

    with pytest.raises(RuntimeError, match="作品下载失败 1/1.*TEST_DOWNLOAD_FAILED"):
        downloader.userDownload([make_aweme()], tmp_path)
