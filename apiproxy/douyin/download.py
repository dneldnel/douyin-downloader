#!/usr/bin/env python
# -*- coding: utf-8 -*-


import os
import json
import time
import requests
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, wait, ALL_COMPLETED
from typing import List, Optional, Set
from pathlib import Path

# import asyncio  # 暂时注释掉
# import aiohttp  # 暂时注释掉
import logging
from rich.console import Console
from rich.progress import (
    Progress,
    SpinnerColumn,
    TextColumn,
    BarColumn,
    TaskProgressColumn,
    TimeRemainingColumn,
)
from rich.panel import Panel
from rich.text import Text
from rich import print as rprint

from apiproxy.douyin import douyin_headers
from apiproxy.common import utils

logger = logging.getLogger("douyin_downloader")
console = Console()


class Download(object):
    def __init__(
        self,
        thread=5,
        music=True,
        cover=True,
        avatar=True,
        resjson=True,
        folderstyle=True,
    ):
        self.thread = thread
        self.music = music
        self.cover = cover
        self.avatar = avatar
        self.resjson = resjson
        self.folderstyle = folderstyle
        self.console = Console()
        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeRemainingColumn(),
            transient=False,
        )
        self.retry_times = 3
        self.chunk_size = 8192
        self.timeout = 30

    def _download_media(self, url: str, path: Path, desc: str) -> bool:
        """通用下载方法，处理所有类型的媒体下载"""
        if path.exists():
            self.console.print(f"[cyan]⏭️  跳过已存在: {desc}[/]")
            return True

        # 使用新的断点续传下载方法替换原有的下载逻辑
        return self.download_with_resume(url, path, desc)

    def _build_file_name(self, aweme: dict) -> str:
        return f"{aweme['create_time']}_{utils.replaceStr(aweme['desc'])}"

    def _target_paths(self, save_path: Path, aweme: dict):
        save_path = Path(save_path)
        file_name = self._build_file_name(aweme)
        aweme_path = save_path / file_name if self.folderstyle else save_path
        json_path = aweme_path / f"{file_name}_result.json"
        return file_name, aweme_path, json_path

    def _sort_newest_first(self, awemeList: List[dict]) -> List[dict]:
        return sorted(
            awemeList, key=lambda aweme: aweme.get("create_time", ""), reverse=True
        )

    def _pending_awemes(self, awemeList: List[dict], save_path: Path) -> List[dict]:
        pending = []
        for aweme in self._sort_newest_first(awemeList):
            _, aweme_path, json_path = self._target_paths(save_path, aweme)
            if not self.is_aweme_complete(aweme, aweme_path, json_path):
                pending.append(aweme)
        return pending

    def _has_url(self, data: dict, *keys) -> bool:
        return self._first_url(data, *keys) is not None

    def _first_url(self, data: dict, *keys) -> Optional[str]:
        current = data
        for key in keys:
            if not isinstance(current, dict):
                return None
            current = current.get(key, {})
        if not isinstance(current, list) or not current or not current[0]:
            return None
        return current[0]

    def expected_files(
        self, aweme: dict, aweme_path: Path, json_path: Optional[Path] = None
    ) -> List[Path]:
        """返回一个作品在当前配置下应该存在的本地文件。"""
        name = self._build_file_name(aweme)
        files = []

        if self.resjson:
            files.append(json_path or aweme_path / f"{name}_result.json")

        if aweme["awemeType"] == 0:
            files.append(aweme_path / f"{name}_video.mp4")
        elif aweme["awemeType"] == 1:
            for i, image in enumerate(aweme.get("images", [])):
                files.append(aweme_path / f"{name}_image_{i}.jpeg")

        if self.music and self._has_url(aweme, "music", "play_url", "url_list"):
            music_name = utils.replaceStr(aweme["music"]["title"])
            files.append(aweme_path / f"{name}_music_{music_name}.mp3")

        if (
            self.cover
            and aweme["awemeType"] == 0
            and self._has_url(aweme, "video", "cover", "url_list")
        ):
            files.append(aweme_path / f"{name}_cover.jpeg")

        if self.avatar and self._has_url(aweme, "author", "avatar", "url_list"):
            files.append(aweme_path / f"{name}_avatar.jpeg")

        return files

    def is_aweme_complete(
        self, aweme: dict, aweme_path: Path, json_path: Optional[Path] = None
    ) -> bool:
        return all(
            path.exists() and path.stat().st_size > 0
            for path in self.expected_files(aweme, aweme_path, json_path)
        )

    def complete_aweme_ids(self, savePath: Path) -> Set[str]:
        """从本地结果 JSON 中找出已经完整下载的作品 ID。"""
        complete_ids = set()
        for json_path in Path(savePath).glob("**/*_result.json"):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    aweme = json.load(f)
                aweme_id = aweme.get("aweme_id")
                if aweme_id and self.is_aweme_complete(
                    aweme, json_path.parent, json_path
                ):
                    complete_ids.add(str(aweme_id))
            except Exception as e:
                logger.warning(f"检查本地作品完整性失败: {json_path}, 错误: {str(e)}")
        return complete_ids

    def _download_media_files(
        self, aweme: dict, path: Path, name: str, desc: str
    ) -> None:
        """下载所有媒体文件"""
        try:
            # 下载视频或图集
            if aweme["awemeType"] == 0:  # 视频
                video_path = path / f"{name}_video.mp4"
                if url := self._first_url(aweme, "video", "play_addr", "url_list"):
                    if not self._download_media(url, video_path, f"[视频]{desc}"):
                        raise Exception("视频下载失败")
                elif not video_path.is_file() or video_path.stat().st_size == 0:
                    raise Exception(
                        f"视频下载地址缺失: aweme_id={aweme.get('aweme_id', 'UNKNOWN')}"
                    )

            elif aweme["awemeType"] == 1:  # 图集
                for i, image in enumerate(aweme.get("images", [])):
                    if url := self._first_url(image, "url_list"):
                        image_path = path / f"{name}_image_{i}.jpeg"
                        if not self._download_media(
                            url, image_path, f"[图集{i+1}]{desc}"
                        ):
                            raise Exception(f"图片{i+1}下载失败")
                    else:
                        raise Exception(
                            f"图片{i+1}下载地址缺失: "
                            f"aweme_id={aweme.get('aweme_id', 'UNKNOWN')}"
                        )

            # 下载音乐
            if self.music and (
                url := self._first_url(aweme, "music", "play_url", "url_list")
            ):
                music_name = utils.replaceStr(aweme["music"]["title"])
                music_path = path / f"{name}_music_{music_name}.mp3"
                if not self._download_media(url, music_path, f"[音乐]{desc}"):
                    raise Exception("音乐下载失败")

            # 下载封面
            if self.cover and aweme["awemeType"] == 0:
                if url := self._first_url(aweme, "video", "cover", "url_list"):
                    cover_path = path / f"{name}_cover.jpeg"
                    if not self._download_media(url, cover_path, f"[封面]{desc}"):
                        raise Exception("封面下载失败")

            # 下载头像
            if self.avatar:
                if url := self._first_url(aweme, "author", "avatar", "url_list"):
                    avatar_path = path / f"{name}_avatar.jpeg"
                    if not self._download_media(url, avatar_path, f"[头像]{desc}"):
                        raise Exception("头像下载失败")

        except Exception as e:
            raise Exception(f"下载失败: {str(e)}")

    def awemeDownload(self, awemeDict: dict, savePath: Path) -> None:
        """下载单个作品的所有内容"""
        if not awemeDict:
            raise ValueError("无效的作品数据")

        try:
            # 创建保存目录
            save_path = Path(savePath)
            save_path.mkdir(parents=True, exist_ok=True)

            # 构建文件名
            file_name, aweme_path, json_path = self._target_paths(save_path, awemeDict)
            aweme_path.mkdir(exist_ok=True)

            # 保存JSON数据
            if self.resjson:
                self._save_json(json_path, awemeDict)

            # 下载媒体文件
            desc = file_name[:30]
            self._download_media_files(awemeDict, aweme_path, file_name, desc)

            missing = [
                str(path)
                for path in self.expected_files(awemeDict, aweme_path, json_path)
                if not path.exists() or path.stat().st_size == 0
            ]
            if missing:
                raise RuntimeError(
                    f"作品下载不完整: {awemeDict.get('aweme_id', 'UNKNOWN')}: {missing}"
                )

        except Exception as e:
            logger.error(f"处理作品时出错: {str(e)}")
            raise

    def _save_json(self, path: Path, data: dict) -> None:
        """保存JSON数据"""
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, ensure_ascii=False, indent=2, fp=f)
        except Exception as e:
            raise RuntimeError(f"保存JSON失败: {path}: {str(e)}") from e

    def userDownload(self, awemeList: List[dict], savePath: Path):
        if not awemeList:
            self.console.print("[yellow]⚠️  没有找到可下载的内容[/]")
            return

        save_path = Path(savePath)
        save_path.mkdir(parents=True, exist_ok=True)
        awemeList = self._pending_awemes(awemeList, save_path)

        if not awemeList:
            self.console.print("[green]✅ 本地文件已完整，无需下载[/]")
            return

        start_time = time.time()
        total_count = len(awemeList)
        success_count = 0
        failures = []

        # 显示下载信息面板
        self.console.print(
            Panel(
                Text.assemble(
                    ("下载配置\n", "bold cyan"),
                    (f"总数: {total_count} 个作品\n", "cyan"),
                    (f"线程: {self.thread}\n", "cyan"),
                    (f"保存路径: {save_path}\n", "cyan"),
                ),
                title="抖音下载器",
                border_style="cyan",
            )
        )

        with self.progress:
            download_task = self.progress.add_task("[cyan]📥 下载进度", total=total_count)

            for idx, aweme in enumerate(awemeList, 1):
                desc = utils.replaceStr(aweme.get("desc", ""))[:20]
                self.console.print(f"[cyan][{idx}/{total_count}][/] {desc}")
                try:
                    self.awemeDownload(awemeDict=aweme, savePath=save_path)
                    success_count += 1
                except Exception as e:
                    failures.append((str(aweme.get("aweme_id", "UNKNOWN")), str(e)))
                    self.console.print(f"[red]❌ 下载失败: {str(e)}[/]")
                finally:
                    self.progress.update(download_task, advance=1)

        # 显示下载完成统计
        end_time = time.time()
        duration = end_time - start_time
        minutes = int(duration // 60)
        seconds = int(duration % 60)

        self.console.print(
            Panel(
                Text.assemble(
                    ("下载结束\n", "bold cyan"),
                    (f"成功: {success_count}/{total_count}\n", "green"),
                    (f"失败: {len(failures)}/{total_count}\n", "red"),
                    (f"用时: {minutes}分{seconds}秒\n", "green"),
                    (f"保存位置: {save_path}\n", "green"),
                ),
                title="下载统计",
                border_style="red" if failures else "green",
            )
        )
        if failures:
            details = "; ".join(
                f"aweme_id={aweme_id}: {message}" for aweme_id, message in failures
            )
            raise RuntimeError(f"作品下载失败 {len(failures)}/{total_count}: {details}")

    def download_with_resume(self, url: str, filepath: Path, desc: str) -> bool:
        """支持断点续传的下载方法"""
        file_size = filepath.stat().st_size if filepath.exists() else 0
        headers = {"Range": f"bytes={file_size}-"} if file_size > 0 else {}

        for attempt in range(self.retry_times):
            try:
                response = requests.get(
                    url,
                    headers={**douyin_headers, **headers},
                    stream=True,
                    timeout=self.timeout,
                )

                if response.status_code not in (200, 206):
                    raise Exception(f"HTTP {response.status_code}")

                total_size = int(response.headers.get("content-length", 0)) + file_size
                mode = "ab" if file_size > 0 else "wb"

                task = self.progress.add_task(f"[cyan]⬇️  {desc}", total=total_size)
                if file_size:
                    self.progress.update(task, completed=file_size)

                with open(filepath, mode) as f:
                    for chunk in response.iter_content(chunk_size=self.chunk_size):
                        if chunk:
                            size = f.write(chunk)
                            self.progress.update(task, advance=size)

                self.progress.remove_task(task)
                return True

            except Exception as e:
                logger.warning(f"下载失败 (尝试 {attempt + 1}/{self.retry_times}): {str(e)}")
                if attempt == self.retry_times - 1:
                    self.console.print(f"[red]❌ 下载失败: {desc}\n   {str(e)}[/]")
                    return False
                time.sleep(1)  # 重试前等待


class DownloadManager:
    def __init__(self, max_workers=3):
        self.executor = ThreadPoolExecutor(max_workers=max_workers)

    def download_with_resume(self, url, filepath, callback=None):
        # 检查是否存在部分下载的文件
        file_size = os.path.getsize(filepath) if os.path.exists(filepath) else 0

        headers = {"Range": f"bytes={file_size}-"}

        response = requests.get(url, headers=headers, stream=True)
        total_size = int(response.headers.get("content-length", 0))

        mode = "ab" if file_size > 0 else "wb"

        with open(filepath, mode) as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    if callback:
                        callback(len(chunk))


if __name__ == "__main__":
    pass
