#!/usr/bin/env python3
import argparse
import os
from collections import Counter
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from statistics import mean, median
from typing import Any

from author_style_analysis import (
    AnalysisError,
    ENDING_PATTERNS,
    OPENING_PATTERNS,
    OUTPUT_RELATIVE_PATH,
    STYLE_MARKERS,
    Transcript,
    author_name_for,
    count_terms,
    edge_pattern_statistics,
    format_number,
    marker_statistics,
    percentile,
    read_corpus,
)


DEFAULT_HANLP_HOME = Path("/Volumes/jd/models/hanlp")
MODEL_RELATIVE_PATH = Path(
    "mtl/close_tok_pos_ner_srl_dep_sdp_con_electra_small_20210111_124159"
)
MODEL_ID = "CLOSE_TOK_POS_NER_SRL_DEP_SDP_CON_ELECTRA_SMALL_ZH"
HANLP_TASKS = ("tok/fine", "pos/ctb", "dep", "ner/msra")
HANLP_REPORT_NAME = "author_style_profile_hanlp.md"
COMPARISON_REPORT_NAME = "baseline_vs_hanlp_comparison.md"

POS_DESCRIPTIONS = {
    "AD": "副词",
    "AS": "动态助词",
    "BA": "把字结构",
    "CC": "并列连词",
    "CD": "数词",
    "CS": "从属连词",
    "DEC": "名词化的“的”",
    "DEG": "属格的“的”",
    "DT": "限定词",
    "JJ": "定语形容词",
    "LC": "方位词",
    "M": "量词",
    "MSP": "其他小品词",
    "NN": "普通名词",
    "NR": "专有名词",
    "NT": "时间名词",
    "OD": "序数词",
    "P": "介词",
    "PN": "代词",
    "PU": "标点",
    "SB": "短被动结构",
    "SP": "句末语气词",
    "VA": "谓语形容词",
    "VC": "系动词",
    "VE": "有无动词",
    "VV": "普通动词",
}

POS_GROUPS = {
    "名词": {"NN", "NR", "NT"},
    "动词及谓语形容词": {"VV", "VA", "VC", "VE"},
    "副词": {"AD"},
    "代词": {"PN"},
    "数量表达": {"CD", "OD", "M"},
    "连接词": {"CC", "CS"},
    "介词": {"P"},
    "结构与动态助词": {"AS", "DEC", "DEG", "DEV", "MSP", "SP"},
}

DEPENDENCY_DESCRIPTIONS = {
    "root": "句法根节点",
    "nsubj": "主语",
    "dobj": "直接宾语",
    "pobj": "介词宾语",
    "advmod": "状语修饰",
    "amod": "形容词修饰",
    "nn": "名词复合修饰",
    "rcmod": "关系从句修饰",
    "tmod": "时间修饰",
    "assmod": "所属修饰",
    "assm": "所属标记",
    "cpm": "从句“的”标记",
    "mmod": "情态修饰",
    "nummod": "数量修饰",
    "det": "限定词修饰",
    "clf": "量词修饰",
    "conj": "并列关系",
    "cc": "并列连接",
    "ccomp": "从句补语",
    "xcomp": "开放从句补语",
    "rcomp": "结果补语",
    "dep": "未细分依存",
    "punct": "标点",
}

VERB_TAGS = {"VV", "VA", "VC", "VE"}
FIRST_PERSON_WORDS = {"我", "我们", "咱", "咱们", "本人"}
SECOND_PERSON_WORDS = {"你", "你们", "您", "大家"}
MODAL_WORDS = {
    "应该",
    "必须",
    "需要",
    "可以",
    "能够",
    "可能",
    "一定",
    "千万",
    "值得",
    "敢",
    "要",
    "得",
    "会",
}


@dataclass
class HanlpMetrics:
    segment_count: int = 0
    token_count: int = 0
    pos_counts: Counter[str] = field(default_factory=Counter)
    dependency_counts: Counter[str] = field(default_factory=Counter)
    entity_type_counts: Counter[str] = field(default_factory=Counter)
    entity_text_counts: Counter[str] = field(default_factory=Counter)
    segment_token_lengths: list[int] = field(default_factory=list)
    verb_counts_per_segment: list[int] = field(default_factory=list)
    max_dependency_depths: list[int] = field(default_factory=list)
    dependency_distances: list[int] = field(default_factory=list)
    first_person_count: int = 0
    second_person_count: int = 0
    modal_count: int = 0


def required_model_path(hanlp_home: Path) -> Path:
    model_path = hanlp_home.expanduser().resolve() / MODEL_RELATIVE_PATH
    required = (model_path / "config.json", model_path / "model.pt")
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise AnalysisError(
            f"HANLP_MODEL_NOT_FOUND: expected {', '.join(missing)}; "
            f"download model {MODEL_ID} into {hanlp_home} before analysis"
        )
    return model_path


def load_hanlp_model(hanlp_home: Path) -> tuple[Any, str, Path]:
    model_path = required_model_path(hanlp_home)
    os.environ["HANLP_HOME"] = str(hanlp_home.expanduser().resolve())
    try:
        import hanlp
    except ModuleNotFoundError as exc:
        raise AnalysisError(
            "HANLP_PACKAGE_NOT_INSTALLED: run ./venv/bin/python -m pip install "
            "-r requirements-hanlp.txt"
        ) from exc
    try:
        hanlp_version = version("hanlp")
    except PackageNotFoundError as exc:
        raise AnalysisError("HANLP_PACKAGE_VERSION_NOT_FOUND") from exc
    try:
        model = hanlp.load(str(model_path))
    except Exception as exc:
        raise AnalysisError(
            f"HANLP_MODEL_LOAD_FAILED: {model_path}: " f"{type(exc).__name__}: {exc}"
        ) from exc
    return model, hanlp_version, model_path


def dependency_depths(dependencies: list[list[Any]]) -> tuple[list[int], list[int]]:
    heads = [int(item[0]) for item in dependencies]
    size = len(heads)
    depths = []
    distances = []
    for index, head in enumerate(heads, start=1):
        if head < 0 or head > size:
            raise AnalysisError(
                f"HANLP_DEPENDENCY_HEAD_INVALID: token={index}, head={head}, size={size}"
            )
        if head:
            distances.append(abs(index - head))
        seen = set()
        current = index
        depth = 0
        while current:
            if current in seen:
                raise AnalysisError(
                    f"HANLP_DEPENDENCY_CYCLE: token={index}, current={current}"
                )
            seen.add(current)
            current = heads[current - 1]
            depth += 1
        depths.append(depth)
    return depths, distances


def update_metrics(metrics: HanlpMetrics, annotation: dict[str, Any]) -> None:
    missing = [task for task in HANLP_TASKS if task not in annotation]
    if missing:
        raise AnalysisError(f"HANLP_TASK_OUTPUT_MISSING: {', '.join(missing)}")

    sentence_lists = [annotation[task] for task in HANLP_TASKS]
    expected = len(sentence_lists[0])
    if any(len(items) != expected for items in sentence_lists[1:]):
        raise AnalysisError("HANLP_TASK_SENTENCE_COUNT_MISMATCH")

    for tokens, pos_tags, dependencies, entities in zip(*sentence_lists):
        if not (len(tokens) == len(pos_tags) == len(dependencies)):
            raise AnalysisError(
                "HANLP_TASK_TOKEN_COUNT_MISMATCH: "
                f"tok={len(tokens)}, pos={len(pos_tags)}, dep={len(dependencies)}"
            )
        metrics.segment_count += 1
        metrics.token_count += len(tokens)
        metrics.segment_token_lengths.append(len(tokens))
        metrics.pos_counts.update(pos_tags)
        metrics.verb_counts_per_segment.append(
            sum(tag in VERB_TAGS for tag in pos_tags)
        )
        metrics.first_person_count += sum(
            token in FIRST_PERSON_WORDS for token in tokens
        )
        metrics.second_person_count += sum(
            token in SECOND_PERSON_WORDS for token in tokens
        )
        metrics.modal_count += sum(token in MODAL_WORDS for token in tokens)

        relations = [str(item[1]) for item in dependencies]
        metrics.dependency_counts.update(relations)
        depths, distances = dependency_depths(dependencies)
        metrics.max_dependency_depths.append(max(depths, default=0))
        metrics.dependency_distances.extend(distances)

        for entity in entities:
            if len(entity) < 2:
                raise AnalysisError(f"HANLP_NER_ITEM_INVALID: {entity}")
            text, entity_type = str(entity[0]), str(entity[1])
            metrics.entity_text_counts[text] += 1
            metrics.entity_type_counts[entity_type] += 1


def analyze_segments(model: Any, segments: list[str], batch_size: int) -> HanlpMetrics:
    if batch_size <= 0:
        raise AnalysisError(f"HANLP_BATCH_SIZE_INVALID: {batch_size}")
    metrics = HanlpMetrics()
    for start in range(0, len(segments), batch_size):
        batch = segments[start : start + batch_size]
        try:
            annotation = model(batch, tasks=list(HANLP_TASKS))
        except Exception as exc:
            end = min(start + batch_size, len(segments))
            raise AnalysisError(
                f"HANLP_INFERENCE_FAILED: segment_range={start + 1}-{end}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        update_metrics(metrics, annotation)
        completed = min(start + batch_size, len(segments))
        print(f"HANLP_PROGRESS: {completed}/{len(segments)}", flush=True)
    return metrics


def grouped_pos_counts(metrics: HanlpMetrics) -> dict[str, int]:
    grouped = {
        name: sum(metrics.pos_counts[tag] for tag in tags)
        for name, tags in POS_GROUPS.items()
    }
    covered_tags = set().union(*POS_GROUPS.values())
    grouped["其他"] = sum(
        count for tag, count in metrics.pos_counts.items() if tag not in covered_tags
    )
    return grouped


def perspective_for(first_count: int, second_count: int) -> str:
    if second_count > first_count * 1.5:
        return "明显偏向第二人称和对话式表达"
    if first_count > second_count * 1.5:
        return "明显偏向第一人称经验表达"
    return "第一人称经验与第二人称对话并用"


def baseline_metrics(documents: list[Transcript]) -> dict[str, Any]:
    total_chars = sum(document.char_count for document in documents)
    segment_lengths = [
        len("".join(segment.split()))
        for document in documents
        for segment in document.segments
    ]
    first_count = sum(
        count_terms(document.text, ("我们", "咱们", "我")) for document in documents
    )
    second_count = sum(
        count_terms(document.text, ("你们", "大家", "你")) for document in documents
    )
    markers = marker_statistics(documents, STYLE_MARKERS)
    openings = edge_pattern_statistics(documents, OPENING_PATTERNS, opening=True)
    endings = edge_pattern_statistics(documents, ENDING_PATTERNS, opening=False)
    return {
        "segment_char_median": median(segment_lengths),
        "perspective": perspective_for(first_count, second_count),
        "first_rate": first_count / total_chars * 1000,
        "second_rate": second_count / total_chars * 1000,
        "top_markers": sorted(
            markers, key=lambda row: (-float(row["per_1000"]), str(row["name"]))
        )[:2],
        "top_opening": max(
            openings, key=lambda row: (float(row["coverage"]), str(row["name"]))
        ),
        "top_ending": max(
            endings, key=lambda row: (float(row["coverage"]), str(row["name"]))
        ),
    }


def render_hanlp_report(
    user_dir: Path,
    documents: list[Transcript],
    metrics: HanlpMetrics,
    hanlp_version: str,
    model_path: Path,
) -> str:
    author_name = author_name_for(user_dir)
    grouped = grouped_pos_counts(metrics)
    perspective = perspective_for(
        metrics.first_person_count, metrics.second_person_count
    )
    multi_predicate = sum(count >= 2 for count in metrics.verb_counts_per_segment)
    pos_top = metrics.pos_counts.most_common(15)
    dep_top = metrics.dependency_counts.most_common(15)
    entity_top = metrics.entity_text_counts.most_common(15)

    lines = [
        f"# {author_name}作者HanLP风格特征说明",
        "",
        "## 一、分析边界与模型",
        "",
        f"- 作者目录：`{user_dir}`",
        f"- 唯一输入：`{user_dir / 'asr' / 'post'}/*.txt`",
        f"- 文稿数：**{len(documents)}篇**",
        f"- HanLP处理语段：**{metrics.segment_count}条**",
        f"- HanLP分词总数：**{metrics.token_count}个**",
        f"- HanLP版本：`{hanlp_version}`",
        f"- 模型：`{MODEL_ID}`",
        f"- 本地模型路径：`{model_path}`",
        f"- 启用任务：`{', '.join(HANLP_TASKS)}`",
        "- 本报告不覆盖原有jieba/TF-IDF报告，只增加词性、依存句法和命名实体维度。",
        "- ASR错词会继续影响HanLP标注；HanLP能细化语法观察，但不能恢复作者未被正确转写的原话。",
        "",
        "## 二、词性组成",
        "",
        "| 词性组 | 数量 | 占全部分词 |",
        "|---|---:|---:|",
    ]
    lines.extend(
        f"| {name} | {count} | {count / metrics.token_count * 100:.2f}% |"
        for name, count in grouped.items()
    )
    lines.extend(
        [
            "",
            "### 高频CTB词性",
            "",
            "| 标签 | 含义 | 数量 | 占比 |",
            "|---|---|---:|---:|",
        ]
    )
    lines.extend(
        f"| `{tag}` | {POS_DESCRIPTIONS.get(tag, '未映射标签')} | {count} | {count / metrics.token_count * 100:.2f}% |"
        for tag, count in pos_top
    )

    lines.extend(
        [
            "",
            "## 三、句法复杂度",
            "",
            "| 指标 | 结果 |",
            "|---|---:|",
            f"| 单语段HanLP分词中位数 | {format_number(median(metrics.segment_token_lengths))} |",
            f"| 单语段HanLP分词四分位区间 | {format_number(percentile(metrics.segment_token_lengths, 0.25))}–{format_number(percentile(metrics.segment_token_lengths, 0.75))} |",
            f"| 单语段动词/谓语形容词均值 | {mean(metrics.verb_counts_per_segment):.2f} |",
            f"| 含两个及以上谓语成分的语段 | {multi_predicate}/{metrics.segment_count}（{multi_predicate / metrics.segment_count * 100:.1f}%） |",
            f"| 最大依存深度中位数 | {format_number(median(metrics.max_dependency_depths))} |",
            f"| 最大依存深度四分位区间 | {format_number(percentile(metrics.max_dependency_depths, 0.25))}–{format_number(percentile(metrics.max_dependency_depths, 0.75))} |",
            f"| 平均依存距离 | {mean(metrics.dependency_distances):.2f} |",
            "",
            "### 高频依存关系",
            "",
            "| 关系 | 含义 | 数量 | 占全部分词 |",
            "|---|---|---:|---:|",
        ]
    )
    lines.extend(
        f"| `{relation}` | {DEPENDENCY_DESCRIPTIONS.get(relation, '未映射关系')} | {count} | {count / metrics.token_count * 100:.2f}% |"
        for relation, count in dep_top
    )

    token_denominator = metrics.token_count / 1000
    lines.extend(
        [
            "",
            "## 四、人称、情态与口播指向",
            "",
            "| 指标 | 数量 | 每千词 |",
            "|---|---:|---:|",
            f"| 第一人称代词 | {metrics.first_person_count} | {metrics.first_person_count / token_denominator:.2f} |",
            f"| 第二人称及“大家” | {metrics.second_person_count} | {metrics.second_person_count / token_denominator:.2f} |",
            f"| 情态/建议候选词 | {metrics.modal_count} | {metrics.modal_count / token_denominator:.2f} |",
            "",
            f"HanLP按完整词元统计后，叙述视角仍表现为：**{perspective}**。",
            "",
            "## 五、命名实体",
            "",
            "命名实体更多反映作者依赖的案例和题材，不直接等同于文风。",
            "",
            "| 实体类型 | 数量 |",
            "|---|---:|",
        ]
    )
    if metrics.entity_type_counts:
        lines.extend(
            f"| `{entity_type}` | {count} |"
            for entity_type, count in metrics.entity_type_counts.most_common()
        )
    else:
        lines.append("| 无 | 0 |")
    lines.extend(
        [
            "",
            "### 高频实体",
            "",
            "| 实体 | 次数 |",
            "|---|---:|",
        ]
    )
    if entity_top:
        lines.extend(f"| {text} | {count} |" for text, count in entity_top)
    else:
        lines.append("| 无 | 0 |")

    verb_count = grouped["动词及谓语形容词"]
    noun_count = grouped["名词"]
    adverb_count = grouped["副词"]
    lines.extend(
        [
            "",
            "## 六、HanLP新增的细化发现",
            "",
            f"1. 动词及谓语形容词占**{verb_count / metrics.token_count * 100:.2f}%**，名词占**{noun_count / metrics.token_count * 100:.2f}%**；这量化了谓语性语法资源与名词性语法资源的占比，但不能单独证明内容功能。",
            f"2. 副词占**{adverb_count / metrics.token_count * 100:.2f}%**，给出了修饰性语法资源的密度；程度、范围、时间等功能仍需结合原句判读。",
            f"3. **{multi_predicate / metrics.segment_count * 100:.1f}%**的ASR语段包含两个及以上谓语成分，说明短语段不一定只有单一语法动作。",
            f"4. 依存树最大深度中位数为**{format_number(median(metrics.max_dependency_depths))}**，平均依存距离为**{mean(metrics.dependency_distances):.2f}**，提供了基础报告没有的句法嵌套和跨词关联证据。",
            f"5. 情态/建议候选词为**{metrics.modal_count / token_denominator:.2f}次/千词**；其中“会”“要”“得”可能存在非情态用法，因此它是细化行动建议倾向的辅助证据。",
            "6. 命名实体统计能区分案例、人物、地点和机构依赖，但它属于题材层，不应直接写进风格提示词。",
            "",
        ]
    )
    return "\n".join(lines)


def render_comparison_report(
    user_dir: Path,
    documents: list[Transcript],
    metrics: HanlpMetrics,
    baseline: dict[str, Any],
    baseline_report_path: Path,
    hanlp_report_path: Path,
) -> str:
    author_name = author_name_for(user_dir)
    hanlp_perspective = perspective_for(
        metrics.first_person_count, metrics.second_person_count
    )
    perspective_status = (
        "一致" if hanlp_perspective == baseline["perspective"] else "出现差异"
    )
    top_marker_names = "、".join(str(row["name"]) for row in baseline["top_markers"])
    multi_predicate = sum(count >= 2 for count in metrics.verb_counts_per_segment)
    grouped = grouped_pos_counts(metrics)
    entity_total = sum(metrics.entity_type_counts.values())

    return "\n".join(
        [
            f"# {author_name}基础分析与HanLP分析对比",
            "",
            "## 一、同源对比条件",
            "",
            f"- 两次分析均使用：`{user_dir / 'asr' / 'post'}/*.txt`",
            f"- 文稿数：**{len(documents)}篇**",
            f"- 基础报告：`{baseline_report_path}`",
            f"- HanLP报告：`{hanlp_report_path}`",
            "- 没有读取sidecar文本或`_rewrite.txt`，因此差异来自分析方法，不来自输入语料变化。",
            "",
            "## 二、原结论是否发生变化",
            "",
            "| 原基础结论 | HanLP补充证据 | 判断 |",
            "|---|---|---|",
            f"| 以短语段快速推进；语段字数中位数{format_number(baseline['segment_char_median'])} | HanLP分词中位数{format_number(median(metrics.segment_token_lengths))}，依存深度中位数{format_number(median(metrics.max_dependency_depths))} | 原结论保留，增加句法复杂度刻画 |",
            f"| {baseline['perspective']} | HanLP完整词元统计为：第一人称{metrics.first_person_count}次，第二人称及“大家”{metrics.second_person_count}次 | {perspective_status} |",
            f"| 主要依靠{top_marker_names}组织论述 | 从属连词`CS` {metrics.pos_counts['CS']}次，并列连词`CC` {metrics.pos_counts['CC']}次，状语依存`advmod` {metrics.dependency_counts['advmod']}次 | 原结论保留，增加词性和句法证据 |",
            f"| 开头更常采用{baseline['top_opening']['name']} | HanLP不直接识别传播学意义上的开头类型 | 无新增，继续使用基础规则 |",
            f"| 结尾更常采用{baseline['top_ending']['name']} | 情态/建议候选词共{metrics.modal_count}次 | 原结论保留，增加词表统计辅助证据 |",
            "",
            "## 三、基础分析没有提供的新发现",
            "",
            f"1. **词性结构**：动词及谓语形容词占{grouped['动词及谓语形容词'] / metrics.token_count * 100:.2f}%，名词占{grouped['名词'] / metrics.token_count * 100:.2f}%，副词占{grouped['副词'] / metrics.token_count * 100:.2f}%。",
            f"2. **多谓语密度**：{multi_predicate}/{metrics.segment_count}个语段包含两个及以上谓语成分，占{multi_predicate / metrics.segment_count * 100:.1f}%。",
            f"3. **句法复杂度**：最大依存深度中位数为{format_number(median(metrics.max_dependency_depths))}，平均依存距离为{mean(metrics.dependency_distances):.2f}。",
            f"4. **命名实体依赖**：共识别{entity_total}个实体，可用于区分人物、机构、地点等案例素材，但不能当作文风。",
            f"5. **情态表达**：共命中{metrics.modal_count}个情态/建议候选词，为强判断和行动建议提供辅助证据，但不等同于逐词语义消歧。",
            "",
            "## 四、比较结论",
            "",
            "HanLP没有替代基础报告中的篇幅、TF-IDF、固定表达和首尾模式分析，也没有自动理解“钩子”“传播节奏”等内容功能。它的主要价值是把原有结论进一步拆成**词性构成、谓语密度、依存深度、依存关系、情态表达和命名实体**。",
            "",
            f"对{author_name}这批样本，HanLP应当作为**第二层语法证据**保留，而不是替换第一版。最终作者画像应采用“基础统计结论 + HanLP句法细化”的组合。",
            "",
        ]
    )


def analyze_user_dir_with_hanlp(
    user_dir: Path,
    model: Any,
    hanlp_version: str,
    model_path: Path,
    batch_size: int,
) -> tuple[Path, Path, HanlpMetrics]:
    resolved_user_dir = user_dir.expanduser().resolve()
    documents = read_corpus(resolved_user_dir)
    baseline_report_path = resolved_user_dir / OUTPUT_RELATIVE_PATH
    if not baseline_report_path.is_file():
        raise AnalysisError(f"BASELINE_REPORT_NOT_FOUND: {baseline_report_path}")

    segments = [segment for document in documents for segment in document.segments]
    metrics = analyze_segments(model, segments, batch_size)
    baseline = baseline_metrics(documents)
    output_dir = resolved_user_dir / "style_analysis"
    hanlp_report_path = output_dir / HANLP_REPORT_NAME
    comparison_report_path = output_dir / COMPARISON_REPORT_NAME
    hanlp_report_path.write_text(
        render_hanlp_report(
            resolved_user_dir, documents, metrics, hanlp_version, model_path
        ),
        encoding="utf-8",
    )
    comparison_report_path.write_text(
        render_comparison_report(
            resolved_user_dir,
            documents,
            metrics,
            baseline,
            baseline_report_path,
            hanlp_report_path,
        ),
        encoding="utf-8",
    )
    return hanlp_report_path, comparison_report_path, metrics


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="对单个作者的原始ASR文稿运行本地HanLP，并与基础风格报告比较。")
    parser.add_argument("--user-dir", required=True, type=Path)
    parser.add_argument("--hanlp-home", type=Path, default=DEFAULT_HANLP_HOME)
    parser.add_argument("--batch-size", type=int, default=256)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        model, hanlp_version, model_path = load_hanlp_model(args.hanlp_home)
        hanlp_report, comparison_report, metrics = analyze_user_dir_with_hanlp(
            args.user_dir,
            model,
            hanlp_version,
            model_path,
            args.batch_size,
        )
    except AnalysisError as exc:
        raise SystemExit(str(exc)) from exc
    print(
        f"HANLP_STYLE_REPORT_WRITTEN: {hanlp_report}\n"
        f"HANLP_COMPARISON_REPORT_WRITTEN: {comparison_report}\n"
        f"HANLP_SEGMENTS: {metrics.segment_count}\n"
        f"HANLP_TOKENS: {metrics.token_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
