import pytest
import yaml

from download_start import (
    add_config_link,
    channel_link_from_dir,
    choose_min_likes,
    choose_link,
    filter_plans_by_min_likes,
    like_bucket_counts,
    parse_args,
    pending_awemes,
)


def test_parse_args_defaults_to_all(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["download_start.py"])

    args = parse_args()

    assert args.postnumber == 0
    assert args.pages == 0
    assert args.min_likes is None
    assert args.add_link is None
    assert args.channel_link is None
    assert args.channel_dir is None


def test_add_config_link(tmp_path) -> None:
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        "link:\n- https://example.com/old\npath: ./Downloaded/\n",
        encoding="utf-8",
    )

    add_config_link(config_path, "https://example.com/new")

    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert config["link"] == [
        "https://example.com/old",
        "https://example.com/new",
    ]
    assert config["path"] == "./Downloaded/"


def test_add_config_link_rejects_duplicate(tmp_path) -> None:
    config_path = tmp_path / "config.yml"
    config_path.write_text("link:\n- https://example.com/old\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="频道链接已存在"):
        add_config_link(config_path, "https://example.com/old")


def test_channel_link_from_dir_reads_author_sec_uid(tmp_path) -> None:
    channel_dir = tmp_path / "user_name_not-used"
    result_path = channel_dir / "post" / "item" / "item_result.json"
    result_path.parent.mkdir(parents=True)
    result_path.write_text(
        '{"author": {"sec_uid": "sec_uid_with_underscores"}}', encoding="utf-8"
    )

    assert channel_link_from_dir(channel_dir) == (
        "https://www.douyin.com/user/sec_uid_with_underscores"
    )


def test_pending_awemes_filters_complete_ids() -> None:
    awemes = [{"aweme_id": "1"}, {"aweme_id": 2}, {"aweme_id": "3"}]

    assert pending_awemes(awemes, {"1", "3"}) == [{"aweme_id": 2}]


def test_pending_awemes_requires_aweme_id() -> None:
    with pytest.raises(SystemExit, match="缺少 aweme_id"):
        pending_awemes([{"desc": "missing"}], set())


def test_like_bucket_counts() -> None:
    awemes = [
        {"statistics": {"digg_count": 999}},
        {"statistics": {"digg_count": 1000}},
        {"statistics": {"digg_count": 2999}},
        {"statistics": {"digg_count": 3000}},
        {"statistics": {"digg_count": 9999}},
        {"statistics": {"digg_count": 10000}},
        {"statistics": {"digg_count": 19999}},
        {"statistics": {"digg_count": 20000}},
        {"statistics": {"digg_count": "bad"}},
    ]

    assert like_bucket_counts(awemes) == [
        ("1000 以下", 2),
        ("1000-3000", 2),
        ("3000-10000", 2),
        ("10000-20000", 2),
        ("20000 以上", 1),
    ]


def test_filter_plans_by_min_likes() -> None:
    plans = [
        {
            "mode": "post",
            "pending": [
                {"aweme_id": "1", "statistics": {"digg_count": 2999}},
                {"aweme_id": "2", "statistics": {"digg_count": 3000}},
                {"aweme_id": "3", "statistics": {"digg_count": 12000}},
            ],
        }
    ]

    filtered = filter_plans_by_min_likes(plans, 3000)

    assert [item["aweme_id"] for item in filtered[0]["pending"]] == ["2", "3"]
    assert [item["aweme_id"] for item in plans[0]["pending"]] == ["1", "2", "3"]


def test_choose_min_likes(monkeypatch, capsys) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "3")
    plans = [
        {
            "pending": [
                {"statistics": {"digg_count": 999}},
                {"statistics": {"digg_count": 3000}},
            ]
        }
    ]

    assert choose_min_likes(plans) == 3000
    output = capsys.readouterr().out
    assert "待下载作品点赞分布" in output
    assert "3000 以上" in output


def test_choose_link_shows_channel_names(monkeypatch, capsys) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "2")
    infos = [
        {"name": "频道A", "link": "https://example.com/a"},
        {"name": "频道B", "link": "https://example.com/b"},
    ]

    assert choose_link(infos) == "https://example.com/b"
    assert "频道B  https://example.com/b" in capsys.readouterr().out
