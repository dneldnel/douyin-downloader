from pathlib import Path

import pytest

from author_style_analysis import (
    AnalysisError,
    analyze_user_dir,
    author_name_for,
    read_corpus,
    transcript_paths_for,
)


def write_corpus(user_dir: Path) -> None:
    asr_dir = user_dir / "asr" / "post"
    asr_dir.mkdir(parents=True)
    (asr_dir / "a.txt").write_text(
        "为什么真正厉害的人都在持续行动\n因为他们知道目标只是开始\n所以关键是每天行动",
        encoding="utf-8",
    )
    (asr_dir / "b.txt").write_text(
        "很多人为什么总在等待机会\n真正重要的是先开始行动\n所以不要只看结果",
        encoding="utf-8",
    )


def test_only_reads_canonical_author_asr_directory(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    write_corpus(user_dir)
    (user_dir / "asr" / "post" / "a_rewrite.txt").write_text("改写污染", encoding="utf-8")
    sidecar_dir = user_dir / "post" / "item"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / "a.txt").write_text("重复副本", encoding="utf-8")
    (sidecar_dir / "a_rewrite.txt").write_text("改写污染", encoding="utf-8")

    paths = transcript_paths_for(user_dir)

    assert [path.name for path in paths] == ["a.txt", "b.txt"]
    assert all(path.parent == user_dir / "asr" / "post" for path in paths)


def test_missing_author_asr_directory_fails_clearly(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    user_dir.mkdir(parents=True)

    with pytest.raises(AnalysisError, match="AUTHOR_ASR_DIRECTORY_NOT_FOUND"):
        transcript_paths_for(user_dir)


def test_requires_multiple_transcripts(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    asr_dir = user_dir / "asr" / "post"
    asr_dir.mkdir(parents=True)
    (asr_dir / "only.txt").write_text("只有一篇有效文稿", encoding="utf-8")

    with pytest.raises(AnalysisError, match="AUTHOR_TRANSCRIPTS_INSUFFICIENT"):
        transcript_paths_for(user_dir)


def test_generates_one_author_markdown_report(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    write_corpus(user_dir)

    output_path, document_count, total_chars = analyze_user_dir(user_dir)
    report = output_path.read_text(encoding="utf-8")

    assert author_name_for(user_dir) == "测试作者"
    assert output_path == user_dir / "style_analysis" / "author_style_profile.md"
    assert document_count == 2
    assert total_chars > 0
    assert "# 测试作者作者风格特征说明" in report
    assert "有效ASR文稿：**2篇**" in report
    assert "唯一输入" in report
    assert "可用于生成的风格约束" in report
    phrase_section = report.split("### 重复短语", 1)[1].split("## 四", 1)[0]
    assert "0/2" not in phrase_section


def test_empty_transcript_fails_before_writing_report(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    write_corpus(user_dir)
    (user_dir / "asr" / "post" / "b.txt").write_text(" \n", encoding="utf-8")

    with pytest.raises(AnalysisError, match="AUTHOR_TRANSCRIPT_EMPTY"):
        read_corpus(user_dir)

    assert not (user_dir / "style_analysis").exists()
