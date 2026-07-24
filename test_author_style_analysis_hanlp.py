from pathlib import Path

import pytest

from author_style_analysis import AnalysisError, analyze_user_dir
from author_style_analysis_hanlp import (
    COMPARISON_REPORT_NAME,
    HANLP_REPORT_NAME,
    HanlpMetrics,
    analyze_user_dir_with_hanlp,
    dependency_depths,
    required_model_path,
    update_metrics,
)


class FakeHanlpModel:
    def __call__(self, sentences, tasks):
        assert tasks == ["tok/fine", "pos/ctb", "dep", "ner/msra"]
        return {
            "tok/fine": [["我", "持续", "行动"] for _ in sentences],
            "pos/ctb": [["PN", "AD", "VV"] for _ in sentences],
            "dep": [[[3, "nsubj"], [3, "advmod"], [0, "root"]] for _ in sentences],
            "ner/msra": [[] for _ in sentences],
        }


def write_corpus(user_dir: Path) -> None:
    asr_dir = user_dir / "asr" / "post"
    asr_dir.mkdir(parents=True)
    (asr_dir / "a.txt").write_text(
        "为什么真正厉害的人都在持续行动\n因为他们知道目标只是开始",
        encoding="utf-8",
    )
    (asr_dir / "b.txt").write_text(
        "很多人为什么总在等待机会\n真正重要的是先开始行动",
        encoding="utf-8",
    )


def test_dependency_depths_rejects_cycles() -> None:
    with pytest.raises(AnalysisError, match="HANLP_DEPENDENCY_CYCLE"):
        dependency_depths([[2, "dep"], [1, "dep"]])


def test_update_metrics_requires_all_tasks() -> None:
    with pytest.raises(AnalysisError, match="HANLP_TASK_OUTPUT_MISSING"):
        update_metrics(HanlpMetrics(), {"tok/fine": []})


def test_missing_model_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(AnalysisError, match="HANLP_MODEL_NOT_FOUND"):
        required_model_path(tmp_path)


def test_generates_hanlp_and_comparison_reports(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_测试作者_secuid"
    write_corpus(user_dir)
    analyze_user_dir(user_dir)
    model_path = tmp_path / "model"

    hanlp_report, comparison_report, metrics = analyze_user_dir_with_hanlp(
        user_dir,
        FakeHanlpModel(),
        "test-version",
        model_path,
        batch_size=2,
    )

    assert hanlp_report == user_dir / "style_analysis" / HANLP_REPORT_NAME
    assert comparison_report == user_dir / "style_analysis" / COMPARISON_REPORT_NAME
    assert metrics.segment_count == 4
    assert metrics.token_count == 12
    assert "HanLP新增的细化发现" in hanlp_report.read_text(encoding="utf-8")
    comparison = comparison_report.read_text(encoding="utf-8")
    assert "原结论是否发生变化" in comparison
    assert "差异来自分析方法，不来自输入语料变化" in comparison
