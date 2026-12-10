#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml

from apiproxy.common.abogus import USER_AGENT
from apiproxy.common.websign import build_detail_url, has_uifid, parse_cookies

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "config.yml"
DEFAULT_OUTPUT_ROOT = ROOT / "Downloaded" / "single"
DETAIL_URL = "https://www.douyin.com/aweme/v1/web/aweme/detail/"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="下载单个抖音视频并生成 ASR 文本。")
    parser.add_argument("link", help="单个抖音视频分享链接或网页链接")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model", type=Path, help="本地 faster-whisper 模型目录")
    parser.add_argument("--language", default="zh", help="语言代码，例如 zh")
    parser.add_argument("--device", default="cpu", help="cpu / cuda / auto")
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--force-asr", action="store_true", help="覆盖已有 ASR 文本")
    return parser.parse_args()


def load_cookie(config_path: Path) -> str:
    config_path = config_path.expanduser().resolve()
    if not config_path.is_file():
        raise RuntimeError(f"CONFIG_NOT_FOUND: {config_path}")

    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    cookies = config.get("cookies")
    if cookies is not None:
        if not isinstance(cookies, dict) or not cookies:
            raise RuntimeError(f"CONFIG_COOKIES_INVALID: {config_path}: cookies")
        invalid = [key for key, value in cookies.items() if not key or value is None]
        if invalid:
            raise RuntimeError(
                f"CONFIG_COOKIES_INVALID: {config_path}: {','.join(map(str, invalid))}"
            )
        return "; ".join(f"{key}={value}" for key, value in cookies.items())

    cookie = config.get("cookie")
    if not isinstance(cookie, str) or not cookie.strip():
        raise RuntimeError(f"CONFIG_COOKIE_NOT_FOUND: {config_path}")
    return cookie.strip()


def request_headers(cookie: str) -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Referer": "https://www.douyin.com/",
        "Cookie": cookie,
    }


def resolve_aweme_id(link: str, headers: dict[str, str]) -> str:
    parsed = urlparse(link)
    if parsed.scheme not in {"http", "https"} or not (
        parsed.netloc == "douyin.com" or parsed.netloc.endswith(".douyin.com")
    ):
        raise RuntimeError(f"DOUYIN_LINK_INVALID: {link}")

    response = requests.get(link, headers=headers, timeout=20)
    response.raise_for_status()
    match = re.search(r"/(?:video|note)/(\d+)", response.url)
    if not match:
        raise RuntimeError(f"DOUYIN_LINK_NOT_SINGLE_VIDEO: {response.url}")
    return match.group(1)


def fetch_aweme(aweme_id: str, headers: dict[str, str]) -> dict:
    cookies = parse_cookies(headers["Cookie"])
    if not has_uifid(cookies):
        raise RuntimeError(
            "AWEME_DETAIL_UIFID_MISSING: Cookie 缺少 UIFID 或 UIFID_TEMP，请先登录抖音并重新导出 config.yml"
        )
    signed_url = build_detail_url(
        aweme_id,
        headers["Cookie"],
        user_agent=headers.get("User-Agent", USER_AGENT),
        require_uifid=True,
    )

    response = requests.get(signed_url, headers=headers, timeout=20)
    if not response.ok:
        detail = response.text.strip().replace("\n", " ")[:160]
        suffix = f", body={detail}" if detail else ""
        raise RuntimeError(f"AWEME_DETAIL_HTTP_ERROR: HTTP={response.status_code}{suffix}")
    try:
        data = response.json()
    except requests.JSONDecodeError as exc:
        raise RuntimeError(
            "AWEME_DETAIL_NOT_JSON: "
            f"HTTP={response.status_code}, content-type={response.headers.get('content-type', '')}"
        ) from exc
    if data.get("status_code") != 0:
        raise RuntimeError(
            f"AWEME_DETAIL_API_FAILED: status_code={data.get('status_code')}"
        )
    aweme = data.get("aweme_detail")
    if not isinstance(aweme, dict):
        raise RuntimeError(f"AWEME_DETAIL_MISSING: {aweme_id}")
    if str(aweme.get("aweme_id")) != aweme_id:
        raise RuntimeError(
            f"AWEME_ID_MISMATCH: requested={aweme_id}, actual={aweme.get('aweme_id')}"
        )
    return aweme


def video_url(aweme: dict) -> str:
    if aweme.get("images") is not None:
        raise RuntimeError(f"AWEME_NOT_VIDEO: {aweme.get('aweme_id')}")
    urls = (aweme.get("video") or {}).get("play_addr", {}).get("url_list") or []
    if not urls or not isinstance(urls[0], str) or not urls[0]:
        raise RuntimeError(f"AWEME_VIDEO_URL_MISSING: {aweme.get('aweme_id')}")
    return urls[0]


def require_nonempty_file(path: Path, error_code: str) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"{error_code}: {path}")


def download_video_file(url: str, video_path: Path, headers: dict[str, str]) -> None:
    partial = video_path.with_suffix(".part")
    with requests.get(url, headers=headers, stream=True, timeout=30) as response:
        response.raise_for_status()
        with partial.open("wb") as file:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    file.write(chunk)
    require_nonempty_file(partial, "VIDEO_DOWNLOAD_EMPTY")
    partial.replace(video_path)


def download_video(
    aweme_id: str, output_root: Path, headers: dict[str, str]
) -> tuple[Path, Path]:
    aweme = fetch_aweme(aweme_id, headers)
    save_path = output_root.expanduser().resolve() / aweme_id
    save_path.mkdir(parents=True, exist_ok=True)
    video_path = save_path / "video.mp4"
    json_path = save_path / "result.json"

    if not video_path.exists():
        download_video_file(video_url(aweme), video_path, headers)
    json_path.write_text(
        json.dumps(aweme, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    require_nonempty_file(video_path, f"VIDEO_DOWNLOAD_INCOMPLETE: {aweme_id}")
    require_nonempty_file(json_path, f"JSON_DOWNLOAD_INCOMPLETE: {aweme_id}")
    return video_path, json_path


def transcribe_video(
    video_path: Path,
    model_path: Path | None,
    language: str,
    device: str,
    compute_type: str,
    beam_size: int,
    force: bool,
) -> Path:
    from faster_whisper import WhisperModel
    from whisper_asr import (
        MODEL_PRESETS,
        check_model_dir,
        format_result,
        resolve_model_dir,
    )

    output_path = video_path.with_suffix(".txt")
    if output_path.exists() and not force:
        require_nonempty_file(output_path, "ASR_OUTPUT_EMPTY")
        print(f"ASR 已存在：{output_path}")
        return output_path

    resolved_model = (model_path or MODEL_PRESETS["large-turbo"]).expanduser().resolve()
    resolved_model = resolve_model_dir(resolved_model)
    check_model_dir(resolved_model)
    model = WhisperModel(
        str(resolved_model),
        device=device,
        compute_type=compute_type,
        local_files_only=True,
    )
    segments_iter, info = model.transcribe(
        str(video_path),
        language=language,
        beam_size=beam_size,
        initial_prompt=None,
    )
    output = format_result(list(segments_iter), info, "txt", False)
    if not output.strip():
        raise RuntimeError(f"ASR_EMPTY_RESULT: {video_path}")

    output_path.write_text(output, encoding="utf-8")
    require_nonempty_file(output_path, "ASR_OUTPUT_WRITE_FAILED")
    return output_path


def main() -> None:
    args = parse_args()
    headers = request_headers(load_cookie(args.config))
    aweme_id = resolve_aweme_id(args.link, headers)
    video_path, json_path = download_video(aweme_id, args.output_root, headers)
    asr_path = transcribe_video(
        video_path,
        args.model,
        args.language,
        args.device,
        args.compute_type,
        args.beam_size,
        args.force_asr,
    )

    print("\n处理完成：")
    print(f"- aweme_id: {aweme_id}")
    print(f"- 视频: {video_path}")
    print(f"- 元数据: {json_path}")
    print(f"- ASR: {asr_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(
            f"SINGLE_VIDEO_ASR_FAILED: {type(exc).__name__}: {exc}"
        ) from None
