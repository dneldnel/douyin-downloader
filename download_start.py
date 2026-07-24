#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
import time
from pathlib import Path

import yaml

import DouYinCommand as command
from apiproxy.common import utils
from apiproxy.douyin import douyin_headers
from apiproxy.douyin.douyin import Douyin
from apiproxy.douyin.download import Download

ROOT = Path(__file__).resolve().parent
USER_MODES = ("post", "like")
LIKE_BUCKETS = (
    ("1000 以下", 0, 1000),
    ("1000-3000", 1000, 3000),
    ("3000-10000", 3000, 10000),
    ("10000-20000", 10000, 20000),
    ("20000 以上", 20000, None),
)
MIN_LIKE_CHOICES = (
    ("全部待下载", 0),
    ("1000 以上", 1000),
    ("3000 以上", 3000),
    ("10000 以上", 10000),
    ("20000 以上", 20000),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="交互式频道下载入口。")
    parser.add_argument("--config", "-F", type=Path, default=ROOT / "config.yml")
    link_group = parser.add_mutually_exclusive_group()
    link_group.add_argument("--channel-link", help="直接预检指定频道，不修改配置")
    link_group.add_argument("--channel-dir", type=Path, help="从本地频道目录读取 sec_uid 并直接预检")
    link_group.add_argument("--add-link", help="新增频道主页链接，并直接预检该频道")
    parser.add_argument(
        "--postnumber", type=int, default=0, help="只预检/下载最近 N 个主页作品，0 表示全量"
    )
    parser.add_argument("--pages", type=int, default=0, help="最多请求页数，0 表示不限制")
    parser.add_argument("--min-likes", type=int, help="只下载点赞数不少于 N 的作品")
    return parser.parse_args()


def load_config(path: Path, require_links: bool = True) -> dict:
    if not path.is_file():
        raise SystemExit(f"配置文件不存在：{path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    config = copy.deepcopy(command.configModel)
    for key in config:
        if key in raw:
            if isinstance(config[key], dict):
                config[key].update(raw[key] or {})
            else:
                config[key] = raw[key]

    if raw.get("cookies"):
        config["cookie"] = "; ".join(f"{k}={v}" for k, v in raw["cookies"].items())
    if config.get("end_time") == "now":
        config["end_time"] = time.strftime("%Y-%m-%d", time.localtime())
    if not command.validate_config(config):
        raise SystemExit(1)
    if require_links and not config["link"]:
        raise SystemExit("config.yml 里没有 link")
    if not config["json"]:
        raise SystemExit("下载预检需要 config.yml 设置 json: true，才能用 aweme_id 对账")

    config["path"] = Path(config["path"])
    if not config["path"].is_absolute():
        config["path"] = ROOT / config["path"]
    config["path"] = config["path"].resolve()
    return config


def add_config_link(path: Path, link: str) -> None:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    links = raw.get("link")
    if links is None:
        links = []
        raw["link"] = links
    if not isinstance(links, list):
        raise SystemExit(f"配置字段 link 必须是列表：{path}")
    if link in links:
        raise SystemExit(f"频道链接已存在：{link}")

    links.append(link)
    path.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def channel_link_from_dir(channel_dir: Path) -> str:
    channel_dir = channel_dir.expanduser().resolve()
    if not channel_dir.is_dir():
        raise SystemExit(f"频道目录不存在：{channel_dir}")

    result_files = sorted(channel_dir.rglob("*_result.json"))
    if not result_files:
        raise SystemExit(f"频道目录没有 result.json，无法读取 sec_uid：{channel_dir}")

    sec_uids = set()
    for path in result_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        sec_uid = (data.get("author") or {}).get("sec_uid")
        if not sec_uid:
            raise SystemExit(f"作品元数据缺少 author.sec_uid：{path}")
        sec_uids.add(sec_uid)
    if len(sec_uids) != 1:
        raise SystemExit(f"频道目录包含多个 author.sec_uid：{channel_dir}: {sorted(sec_uids)}")
    return f"https://www.douyin.com/user/{sec_uids.pop()}"


def make_downloader(config: dict) -> Download:
    return Download(
        thread=config["thread"],
        music=config["music"],
        cover=config["cover"],
        avatar=config["avatar"],
        resjson=config["json"],
        folderstyle=config["folderstyle"],
    )


def count_files(path: Path, pattern: str) -> int:
    return sum(1 for _ in path.rglob(pattern)) if path.is_dir() else 0


def print_local_channels(download_path: Path, dl: Download) -> None:
    user_dirs = sorted(download_path.glob("user_*")) if download_path.is_dir() else []
    print("当前本地频道：")
    if not user_dirs:
        print("  暂无")
        return

    for index, user_dir in enumerate(user_dirs, 1):
        complete = sum(
            len(dl.complete_aweme_ids(user_dir / mode))
            for mode in ("post", "like", "mix")
        )
        print(
            f"{index:2d}) {user_dir.name}  "
            f"视频:{count_files(user_dir, '*.mp4')}  "
            f"音频:{count_files(user_dir, '*.mp3')}  "
            f"JSON:{count_files(user_dir, '*_result.json')}  "
            f"按配置完整:{complete}"
        )


def resolve_link_infos(links: list[str], dy: Douyin) -> list[dict]:
    infos = []
    for link in links:
        key_type, key = dy.getKey(dy.getShareLink(link))
        if key_type != "user":
            infos.append({"name": key_type or "未知类型", "link": link})
            continue

        detail = dy.getUserDetailInfo(key)
        if not detail or not detail.get("user"):
            raise SystemExit(f"获取用户详情失败：{key}")
        infos.append(
            {
                "name": utils.replaceStr(detail["user"]["nickname"]),
                "link": link,
                "sec_uid": key,
            }
        )
    return infos


def choose_link(link_infos: list[dict]) -> str:
    print(f"\nconfig.yml 中可选择链接：{len(link_infos)} 个")
    for index, info in enumerate(link_infos, 1):
        print(f"{index:2d}) {info['name']}  {info['link']}")

    choice = input("选择要预检并下载的链接编号：").strip()
    if not choice.isdigit():
        raise SystemExit(f"无效编号：{choice}")

    index = int(choice)
    if index < 1 or index > len(link_infos):
        raise SystemExit(f"编号超出范围：{choice}")
    return link_infos[index - 1]["link"]


def pending_awemes(awemes: list[dict], complete_ids: set[str]) -> list[dict]:
    pending = []
    for aweme in awemes:
        aweme_id = aweme.get("aweme_id")
        if not aweme_id:
            raise SystemExit("API 返回作品缺少 aweme_id，无法对账")
        if str(aweme_id) not in complete_ids:
            pending.append(aweme)
    return pending


def like_count(aweme: dict) -> int:
    try:
        return int((aweme.get("statistics") or {}).get("digg_count") or 0)
    except (TypeError, ValueError):
        return 0


def like_bucket_counts(awemes: list[dict]) -> list[tuple[str, int]]:
    counts = []
    for label, start, end in LIKE_BUCKETS:
        count = sum(
            1
            for aweme in awemes
            if like_count(aweme) >= start and (end is None or like_count(aweme) < end)
        )
        counts.append((label, count))
    return counts


def print_pending_like_buckets(plans: list[dict]) -> None:
    pending = [aweme for plan in plans for aweme in plan["pending"]]
    if not pending:
        return

    print("\n待下载作品点赞分布：")
    for label, count in like_bucket_counts(pending):
        print(f"- {label}: {count}")


def choose_min_likes(plans: list[dict]) -> int:
    print_pending_like_buckets(plans)
    print("\n选择下载点赞数范围：")
    for index, (label, min_likes) in enumerate(MIN_LIKE_CHOICES, 1):
        suffix = "" if min_likes == 0 else f"（min-likes={min_likes}）"
        print(f"{index:2d}) {label}{suffix}")

    choice = input("选择编号：").strip()
    if not choice.isdigit():
        raise SystemExit(f"无效编号：{choice}")

    index = int(choice)
    if index < 1 or index > len(MIN_LIKE_CHOICES):
        raise SystemExit(f"编号超出范围：{choice}")
    return MIN_LIKE_CHOICES[index - 1][1]


def filter_plans_by_min_likes(plans: list[dict], min_likes: int) -> list[dict]:
    if min_likes <= 0:
        return plans

    filtered = []
    for plan in plans:
        next_plan = dict(plan)
        next_plan["pending"] = [
            aweme for aweme in plan["pending"] if like_count(aweme) >= min_likes
        ]
        filtered.append(next_plan)
    return filtered


def preview_user_download(config: dict, link: str, dl: Download) -> list[dict]:
    if config.get("cookie"):
        douyin_headers["Cookie"] = config["cookie"]

    dy = Douyin(database=False)
    key_type, sec_uid = dy.getKey(dy.getShareLink(link))
    if key_type != "user":
        raise SystemExit(f"当前交互式预检只支持频道主页链接，选中链接类型是：{key_type}")

    detail = dy.getUserDetailInfo(sec_uid)
    if not detail or not detail.get("user"):
        raise SystemExit(f"获取用户详情失败：{sec_uid}")

    nickname = utils.replaceStr(detail["user"]["nickname"])
    user_path = config["path"] / f"user_{nickname}_{sec_uid}"
    plans = []

    for mode in config["mode"]:
        if mode not in USER_MODES:
            raise SystemExit(f"当前交互式预检只支持 post/like，config mode 包含：{mode}")

        mode_path = user_path / mode
        complete_ids = dl.complete_aweme_ids(mode_path)
        awemes = dy.getUserInfo(
            sec_uid,
            mode,
            35,
            config["number"].get(mode, 0),
            False,
            start_time=config.get("start_time", ""),
            end_time=config.get("end_time", ""),
            max_pages=config.get("_max_pages", 0),
        )
        awemes = awemes or []
        pending = pending_awemes(awemes, complete_ids)
        plans.append(
            {
                "mode": mode,
                "path": mode_path,
                "fetched": len(awemes),
                "complete": len(awemes) - len(pending),
                "pending": pending,
            }
        )

    print(f"\n频道：{nickname}")
    for plan in plans:
        print(
            f"- {plan['mode']}: 可下载 {plan['fetched']}，"
            f"本地按配置完整 {plan['complete']}，待补齐 {len(plan['pending'])}"
        )
    return plans


def run_download(plans: list[dict], dl: Download, min_likes: int | None = None) -> None:
    total_before_filter = sum(len(plan["pending"]) for plan in plans)
    if total_before_filter == 0:
        print("\n本地已经完整，无需下载。")
        return

    if min_likes is None:
        min_likes = choose_min_likes(plans)

    plans = filter_plans_by_min_likes(plans, min_likes)
    total = sum(len(plan["pending"]) for plan in plans)
    if total == 0:
        print("\n没有符合条件的待下载作品。")
        return

    if min_likes > 0:
        print(f"\n已筛选：只下载点赞数 >= {min_likes} 的待下载作品")
    answer = input(f"\n确认开始补齐 {total} 个作品？[y/N] ").strip().lower()
    if answer not in ("y", "yes"):
        print("已取消。")
        return

    for plan in plans:
        if plan["pending"]:
            dl.userDownload(plan["pending"], plan["path"])


def main() -> None:
    args = parse_args()
    add_link = args.add_link.strip() if args.add_link is not None else None
    channel_link = args.channel_link.strip() if args.channel_link is not None else None
    if args.channel_dir is not None:
        channel_link = channel_link_from_dir(args.channel_dir)
    if add_link == "":
        raise SystemExit("新增频道链接不能为空")
    if channel_link == "":
        raise SystemExit("频道链接不能为空")

    config_path = args.config.expanduser().resolve()
    config = load_config(
        config_path, require_links=add_link is None and channel_link is None
    )
    config["number"]["post"] = args.postnumber
    config["_max_pages"] = args.pages
    dl = make_downloader(config)
    print_local_channels(config["path"], dl)
    if config.get("cookie"):
        douyin_headers["Cookie"] = config["cookie"]
    dy = Douyin(database=False)
    if channel_link is not None:
        link = channel_link
    elif add_link is None:
        link_infos = resolve_link_infos(config["link"], dy)
        link = choose_link(link_infos)
    else:
        link_infos = resolve_link_infos(config["link"], dy)
        if add_link in config["link"]:
            raise SystemExit(f"频道链接已存在：{add_link}")
        new_infos = resolve_link_infos([add_link], dy)
        new_info = new_infos[0]
        if "sec_uid" not in new_info:
            raise SystemExit(f"新增链接不是频道主页：{new_info['name']}  {add_link}")
        duplicate = next(
            (info for info in link_infos if info.get("sec_uid") == new_info["sec_uid"]),
            None,
        )
        if duplicate is not None:
            raise SystemExit(f"频道已存在：{duplicate['name']}  {duplicate['link']}")
        add_config_link(config_path, add_link)
        print(f"已增加频道：{new_info['name']}  {add_link}")
        link = add_link
    try:
        plans = preview_user_download(config, link, dl)
    except Exception as exc:
        raise SystemExit(f"预检失败：{exc}") from None
    run_download(plans, dl, min_likes=args.min_likes)


if __name__ == "__main__":
    main()
