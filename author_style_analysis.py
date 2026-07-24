#!/usr/bin/env python3
import argparse
import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median, pstdev

import jieba
from sklearn.feature_extraction.text import TfidfVectorizer


jieba.setLogLevel(logging.ERROR)

MIN_TRANSCRIPTS = 2
OUTPUT_RELATIVE_PATH = Path("style_analysis/author_style_profile.md")
TOKEN_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]+")
SEGMENT_SPLIT_RE = re.compile(r"[。！？!?；;]+")
NUMBER_RE = re.compile(
    r"\d+(?:\.\d+)?%?|[零一二两三四五六七八九十百千万亿]{2,}" r"(?:个|条|种|点|年|岁|次|步|大|小|万|亿)?"
)
PUNCTUATION_RE = re.compile(r"[，。！？；：、,.!?;:]")

STOP_WORDS = {
    "一个",
    "一种",
    "一些",
    "这个",
    "那个",
    "这些",
    "那些",
    "就是",
    "其实",
    "然后",
    "因为",
    "所以",
    "但是",
    "而且",
    "如果",
    "可能",
    "可以",
    "已经",
    "还是",
    "没有",
    "不是",
    "什么",
    "怎么",
    "这样",
    "那样",
    "对于",
    "以及",
    "或者",
    "自己",
    "我们",
    "你们",
    "他们",
    "大家",
    "很多",
    "非常",
    "觉得",
    "认为",
    "能够",
    "时候",
    "事情",
    "东西",
    "进行",
    "需要",
    "开始",
    "现在",
    "最后",
    "当然",
    "这种",
    "这种人",
    "为什么",
}

STYLE_MARKERS = {
    "因果解释": (
        "之所以",
        "这意味着",
        "本质上",
        "根源在于",
        "原因是",
        "因为",
        "所以",
        "因此",
        "导致",
    ),
    "转折对照": (
        "与此同时",
        "与其说",
        "但是",
        "不过",
        "然而",
        "反而",
        "而是",
        "相反",
        "其实",
    ),
    "推进列举": (
        "更重要的是",
        "另一方面",
        "接下来",
        "一方面",
        "首先",
        "其次",
        "然后",
        "最后",
        "同时",
        "此外",
        "第一",
        "第二",
        "第三",
    ),
    "强判断": (
        "大概率",
        "说白了",
        "本质上",
        "一定",
        "必须",
        "千万",
        "根本",
        "注定",
        "真正",
        "绝对",
        "往往",
    ),
    "互动引导": (
        "你有没有发现",
        "大家可以",
        "你会发现",
        "你可以",
        "想一想",
        "看看自己",
        "大家",
    ),
    "疑问设问": (
        "你有没有",
        "你知道",
        "为什么",
        "怎么会",
        "如何",
        "什么是",
        "是不是",
        "难道",
    ),
}

OPENING_PATTERNS = {
    "设问切入": ("为什么", "你有没有", "你知道", "如何", "什么是", "怎么"),
    "强判断切入": ("真正", "一定", "千万", "不要", "大多数", "很多人", "这个世界"),
    "第一人称切入": ("我曾经", "我发现", "我认为", "我有", "我的", "我"),
    "情境假设切入": ("如果", "假如", "当你"),
}

ENDING_PATTERNS = {
    "总结判断": ("归根结底", "说到底", "本质上", "总之", "因此", "所以", "这就是"),
    "行动建议": ("一定要", "必须", "记住", "不要", "应该", "可以"),
    "互动号召": ("评论区", "点个赞", "点赞", "关注", "转发", "下期"),
    "反问设问": ("为什么", "怎么", "是不是", "难道", "吗", "呢", "？", "?"),
}

CONTENT_STOP_WORDS = (
    STOP_WORDS
    | {term for terms in STYLE_MARKERS.values() for term in terms}
    | {
        "也就是说",
        "不仅",
        "从而",
        "之后",
        "之前",
        "只要",
        "一下",
        "甚至",
        "为了",
        "所有",
        "这件",
        "里面",
        "问题",
        "视频",
        "内容",
        "知道",
        "发现",
        "看到",
        "那么",
    }
)

PHRASE_BLOCK_TOKENS = {
    "的",
    "了",
    "是",
    "在",
    "和",
    "就",
    "也",
    "都",
    "而",
    "与",
    "或",
    "把",
    "被",
    "让",
    "会",
    "能",
    "又",
    "还",
    "很",
    "更",
    "最",
    "你",
    "我",
    "他",
    "她",
    "它",
}


class AnalysisError(RuntimeError):
    pass


@dataclass(frozen=True)
class Transcript:
    path: Path
    text: str
    segments: tuple[str, ...]
    tokens: tuple[str, ...]
    content_tokens: tuple[str, ...]
    char_count: int


def percentile(values: list[float] | list[int], ratio: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires at least one value")
    position = (len(ordered) - 1) * ratio
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def format_number(value: float, digits: int = 1) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.{digits}f}"


def author_name_for(user_dir: Path) -> str:
    if not user_dir.name.startswith("user_"):
        raise AnalysisError(
            f"AUTHOR_DIRECTORY_NAME_INVALID: expected user_* but found {user_dir.name}"
        )
    label_and_id = user_dir.name.removeprefix("user_")
    if "_" not in label_and_id:
        raise AnalysisError(
            f"AUTHOR_DIRECTORY_NAME_INVALID: expected user_<name>_<id> but found {user_dir.name}"
        )
    author_name, _ = label_and_id.rsplit("_", 1)
    if not author_name:
        raise AnalysisError(f"AUTHOR_NAME_EMPTY: {user_dir}")
    return author_name


def transcript_paths_for(user_dir: Path) -> list[Path]:
    if not user_dir.exists():
        raise AnalysisError(f"AUTHOR_DIRECTORY_NOT_FOUND: {user_dir}")
    if not user_dir.is_dir():
        raise AnalysisError(f"AUTHOR_DIRECTORY_NOT_A_DIRECTORY: {user_dir}")
    author_name_for(user_dir)

    asr_dir = user_dir / "asr" / "post"
    if not asr_dir.is_dir():
        raise AnalysisError(f"AUTHOR_ASR_DIRECTORY_NOT_FOUND: {asr_dir}")

    paths = sorted(
        path for path in asr_dir.glob("*.txt") if not path.name.endswith("_rewrite.txt")
    )
    if not paths:
        raise AnalysisError(f"AUTHOR_TRANSCRIPTS_NOT_FOUND: {asr_dir}/*.txt")
    if len(paths) < MIN_TRANSCRIPTS:
        raise AnalysisError(
            f"AUTHOR_TRANSCRIPTS_INSUFFICIENT: expected >= {MIN_TRANSCRIPTS}, "
            f"found {len(paths)} in {asr_dir}"
        )
    return paths


def segments_for(text: str) -> tuple[str, ...]:
    segments = []
    for line in text.splitlines():
        for segment in SEGMENT_SPLIT_RE.split(line):
            cleaned = segment.strip()
            if cleaned:
                segments.append(cleaned)
    return tuple(segments)


def lexical_tokens_for(text: str) -> tuple[str, ...]:
    return tuple(
        token.lower()
        for token in jieba.lcut(text)
        if TOKEN_RE.fullmatch(token) and token.strip()
    )


def content_tokens_for(tokens: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        token
        for token in tokens
        if len(token) > 1 and token not in CONTENT_STOP_WORDS and not token.isdigit()
    )


def read_transcript(path: Path) -> Transcript:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise AnalysisError(f"AUTHOR_TRANSCRIPT_DECODE_FAILED: {path}: {exc}") from exc
    if not text.strip():
        raise AnalysisError(f"AUTHOR_TRANSCRIPT_EMPTY: {path}")

    segments = segments_for(text)
    if not segments:
        raise AnalysisError(f"AUTHOR_TRANSCRIPT_SEGMENTS_EMPTY: {path}")
    tokens = lexical_tokens_for(text)
    content_tokens = content_tokens_for(tokens)
    if not content_tokens:
        raise AnalysisError(f"AUTHOR_TRANSCRIPT_TOKENS_EMPTY: {path}")
    return Transcript(
        path=path,
        text=text,
        segments=segments,
        tokens=tokens,
        content_tokens=content_tokens,
        char_count=len(re.sub(r"\s+", "", text)),
    )


def read_corpus(user_dir: Path) -> list[Transcript]:
    return [read_transcript(path) for path in transcript_paths_for(user_dir)]


def count_terms(text: str, terms: tuple[str, ...]) -> int:
    pattern = "|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True))
    return len(re.findall(pattern, text))


def marker_statistics(
    documents: list[Transcript], markers: dict[str, tuple[str, ...]]
) -> list[dict[str, float | int | str]]:
    total_chars = sum(document.char_count for document in documents)
    rows = []
    for name, terms in markers.items():
        counts = [count_terms(document.text, terms) for document in documents]
        total = sum(counts)
        rows.append(
            {
                "name": name,
                "count": total,
                "per_1000": total / total_chars * 1000,
                "coverage": sum(count > 0 for count in counts) / len(documents) * 100,
            }
        )
    return rows


def edge_pattern_statistics(
    documents: list[Transcript], patterns: dict[str, tuple[str, ...]], *, opening: bool
) -> list[dict[str, float | int | str]]:
    rows = []
    for name, terms in patterns.items():
        matches = 0
        for document in documents:
            compact = re.sub(r"\s+", "", document.text)
            excerpt = compact[:120] if opening else compact[-120:]
            if count_terms(excerpt, terms):
                matches += 1
        rows.append(
            {
                "name": name,
                "count": matches,
                "coverage": matches / len(documents) * 100,
            }
        )
    return rows


def tfidf_terms(
    documents: list[Transcript], limit: int = 20
) -> list[tuple[str, float]]:
    corpus = [" ".join(document.content_tokens) for document in documents]
    vectorizer = TfidfVectorizer(
        tokenizer=str.split,
        token_pattern=None,
        lowercase=False,
        min_df=2,
        sublinear_tf=True,
    )
    try:
        matrix = vectorizer.fit_transform(corpus)
    except ValueError as exc:
        raise AnalysisError(f"TFIDF_VOCABULARY_EMPTY: {exc}") from exc

    scores = matrix.mean(axis=0).tolist()[0]
    ranked = sorted(
        zip(vectorizer.get_feature_names_out(), scores),
        key=lambda item: (-item[1], item[0]),
    )
    return ranked[:limit]


def word_document_frequency(
    documents: list[Transcript], terms: list[tuple[str, float]]
) -> dict[str, int]:
    token_sets = [set(document.content_tokens) for document in documents]
    return {
        term: sum(term in document_tokens for document_tokens in token_sets)
        for term, _ in terms
    }


def repeated_phrases(
    documents: list[Transcript], limit: int = 20
) -> list[tuple[str, int, int]]:
    total_counts: Counter[str] = Counter()
    document_counts: Counter[str] = Counter()
    for document in documents:
        current_counts: Counter[str] = Counter()
        for segment in document.segments:
            tokens = lexical_tokens_for(segment)
            for size in (2, 3):
                for index in range(len(tokens) - size + 1):
                    window = tokens[index : index + size]
                    if any(
                        token in PHRASE_BLOCK_TOKENS or token.isdigit()
                        for token in window
                    ):
                        continue
                    phrase = "".join(window)
                    if len(phrase) < 4:
                        continue
                    current_counts[phrase] += 1
        total_counts.update(current_counts)
        document_counts.update(current_counts.keys())

    candidates = [
        (phrase, total_count, document_counts[phrase])
        for phrase, total_count in total_counts.items()
        if document_counts[phrase] >= 2
    ]
    return sorted(
        candidates,
        key=lambda item: (-item[2], -item[1], -len(item[0]), item[0]),
    )[:limit]


def representative_documents(
    documents: list[Transcript], limit: int = 3
) -> list[Transcript]:
    target = median([document.char_count for document in documents])
    return sorted(
        documents,
        key=lambda document: (abs(document.char_count - target), document.path.name),
    )[:limit]


def excerpt_for(document: Transcript, *, opening: bool, limit: int = 120) -> str:
    compact = " / ".join(document.segments)
    excerpt = compact[:limit] if opening else compact[-limit:]
    if len(compact) > limit:
        excerpt = f"{excerpt}{'…' if opening else ''}"
        if not opening:
            excerpt = f"…{excerpt}"
    return excerpt.replace("|", "\\|")


def build_report(user_dir: Path, documents: list[Transcript]) -> str:
    author_name = author_name_for(user_dir)
    lengths = [document.char_count for document in documents]
    segments_per_document = [len(document.segments) for document in documents]
    segment_lengths = [
        len(re.sub(r"\s+", "", segment))
        for document in documents
        for segment in document.segments
    ]
    token_counts = [len(document.tokens) for document in documents]
    ttr_values = [
        len(set(document.tokens)) / len(document.tokens) * 100 for document in documents
    ]
    total_chars = sum(lengths)
    punctuation_count = sum(len(PUNCTUATION_RE.findall(doc.text)) for doc in documents)
    number_count = sum(len(NUMBER_RE.findall(doc.text)) for doc in documents)
    first_person_count = sum(
        count_terms(doc.text, ("我们", "咱们", "我")) for doc in documents
    )
    second_person_count = sum(
        count_terms(doc.text, ("你们", "大家", "你")) for doc in documents
    )

    markers = marker_statistics(documents, STYLE_MARKERS)
    openings = edge_pattern_statistics(documents, OPENING_PATTERNS, opening=True)
    endings = edge_pattern_statistics(documents, ENDING_PATTERNS, opening=False)
    words = tfidf_terms(documents)
    phrases = repeated_phrases(documents)
    word_df = word_document_frequency(documents, words)
    samples = representative_documents(documents)

    top_markers = sorted(
        markers, key=lambda row: (-float(row["per_1000"]), str(row["name"]))
    )[:2]
    top_opening = max(
        openings, key=lambda row: (float(row["coverage"]), str(row["name"]))
    )
    top_ending = max(
        endings, key=lambda row: (float(row["coverage"]), str(row["name"]))
    )

    first_person_rate = first_person_count / total_chars * 1000
    second_person_rate = second_person_count / total_chars * 1000
    if second_person_rate > first_person_rate * 1.5:
        perspective = "明显偏向第二人称和对话式表达"
    elif first_person_rate > second_person_rate * 1.5:
        perspective = "明显偏向第一人称经验表达"
    else:
        perspective = "第一人称经验与第二人称对话并用"

    segment_median = median(segment_lengths)
    if segment_median <= 12:
        rhythm = "以短语段快速推进"
    elif segment_median <= 25:
        rhythm = "以中等长度语段连续推进"
    else:
        rhythm = "以较长语段承载完整论述"

    marker_names = "、".join(str(row["name"]) for row in top_markers)
    lines = [
        f"# {author_name}作者风格特征说明",
        "",
        "## 一、分析边界",
        "",
        f"- 作者目录：`{user_dir}`",
        f"- 唯一输入：`{user_dir / 'asr' / 'post'}/*.txt`",
        f"- 有效ASR文稿：**{len(documents)}篇**",
        f"- 总字数：**{total_chars}字**（不计空白）",
        "- 未读取作品目录中的同名sidecar文本，也未读取`_rewrite.txt`等改写稿。",
        "- 本报告描述的是ASR文本呈现出的稳定特征；断句和标点可能受ASR模型影响，不能完全等同于作者原始书面标点习惯。",
        "",
        "## 二、篇幅与口播节奏",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| 单篇字数中位数 | {format_number(median(lengths))} |",
        f"| 单篇字数四分位区间 | {format_number(percentile(lengths, 0.25))}–{format_number(percentile(lengths, 0.75))} |",
        f"| 单篇字数范围 | {min(lengths)}–{max(lengths)} |",
        f"| 单篇字数标准差 | {format_number(pstdev(lengths))} |",
        f"| 单篇语段中位数 | {format_number(median(segments_per_document))} |",
        f"| 单个语段字数中位数 | {format_number(segment_median)} |",
        f"| 单个语段字数四分位区间 | {format_number(percentile(segment_lengths, 0.25))}–{format_number(percentile(segment_lengths, 0.75))} |",
        f"| 单篇分词数中位数 | {format_number(median(token_counts))} |",
        f"| 单篇词汇多样性中位数 | {format_number(median(ttr_values))}% |",
        f"| 标点密度 | {punctuation_count / total_chars * 1000:.2f}次/千字 |",
        f"| 数字表达密度 | {number_count / total_chars * 1000:.2f}次/千字 |",
        "",
        f"整体节奏表现为：**{rhythm}**。词汇多样性采用每篇去重词数/总词数计算，适合观察同一批样本，不宜跨不同长度语料直接比较。",
        "",
        "## 三、内容词与重复表达",
        "",
        "以下TF-IDF结果用于说明作者持续关注的概念和表达，不直接等同于写作风格。仅保留至少出现在两篇文稿中的词项。",
        "",
        "### 高频内容词",
        "",
        "| 词语 | 平均TF-IDF | 覆盖文稿 |",
        "|---|---:|---:|",
    ]
    lines.extend(
        f"| {term} | {score:.4f} | {word_df[term]}/{len(documents)} |"
        for term, score in words
    )
    lines.extend(
        [
            "",
            "### 重复短语",
            "",
            "以下短语来自单个ASR语段内连续出现的分词，不会跨越停用词或语段边界拼接。",
            "",
            "| 短语 | 出现次数 | 覆盖文稿 |",
            "|---|---:|---:|",
        ]
    )
    lines.extend(
        f"| {term} | {count} | {coverage}/{len(documents)} |"
        for term, count, coverage in phrases
    )

    lines.extend(
        [
            "",
            "## 四、逻辑与语气标记",
            "",
            "| 特征 | 总次数 | 每千字 | 文稿覆盖率 |",
            "|---|---:|---:|---:|",
        ]
    )
    lines.extend(
        f"| {row['name']} | {row['count']} | {float(row['per_1000']):.2f} | {float(row['coverage']):.1f}% |"
        for row in markers
    )
    lines.extend(
        [
            "",
            f"最突出的两类表达是**{marker_names}**。叙述视角上，作者{perspective}：第一人称{first_person_rate:.2f}次/千字，第二人称及“大家”{second_person_rate:.2f}次/千字。",
            "",
            "## 五、开头与结尾",
            "",
            "### 开头模式",
            "",
            "| 模式 | 命中文稿 | 覆盖率 |",
            "|---|---:|---:|",
        ]
    )
    lines.extend(
        f"| {row['name']} | {row['count']}/{len(documents)} | {float(row['coverage']):.1f}% |"
        for row in openings
    )
    lines.extend(
        [
            "",
            f"样本中覆盖最高的开头方式是**{top_opening['name']}**（{float(top_opening['coverage']):.1f}%）。",
            "",
            "### 结尾模式",
            "",
            "| 模式 | 命中文稿 | 覆盖率 |",
            "|---|---:|---:|",
        ]
    )
    lines.extend(
        f"| {row['name']} | {row['count']}/{len(documents)} | {float(row['coverage']):.1f}% |"
        for row in endings
    )
    lines.extend(
        [
            "",
            f"样本中覆盖最高的结尾方式是**{top_ending['name']}**（{float(top_ending['coverage']):.1f}%）。",
            "",
            "### 代表性首尾样例",
            "",
        ]
    )
    for document in samples:
        lines.extend(
            [
                f"- **{document.path.stem}**",
                f"  - 开头：{excerpt_for(document, opening=True)}",
                f"  - 结尾：{excerpt_for(document, opening=False)}",
            ]
        )

    lines.extend(
        [
            "",
            "## 六、可用于生成的风格约束",
            "",
            f"1. 篇幅优先落在**{format_number(percentile(lengths, 0.25))}–{format_number(percentile(lengths, 0.75))}字**，这是当前样本的主要分布，不是硬性字数上限。",
            f"2. 口播语段以**{format_number(percentile(segment_lengths, 0.25))}–{format_number(percentile(segment_lengths, 0.75))}字**为主要区间，保持{rhythm}。",
            f"3. 叙述视角采用“**{perspective}**”的方式，不要把说明文写成纯第三人称报告。",
            f"4. 逻辑推进优先体现**{marker_names}**，但不要机械堆叠连接词。",
            f"5. 开头可优先参考“**{top_opening['name']}**”，结尾可优先参考“**{top_ending['name']}**”。",
            "6. 高频内容词只用于判断作者常谈主题，不能把题材词直接当作文风，也不要复制原稿完整句子。",
            "7. ASR错词、断句和标点不作为模仿目标；生成时必须服从新材料中的事实，不得补写材料没有提供的数据或结论。",
            "",
            "## 七、综合画像",
            "",
            f"该作者当前样本呈现出“**{perspective}、{rhythm}、以{marker_names}组织论述**”的稳定表层特征。开头更常采用“{top_opening['name']}”，结尾更常采用“{top_ending['name']}”。真正用于仿写时，应同时参考本报告与同题材原稿；TF-IDF内容词只负责选题和案例检索，不能替代结构、语气与节奏约束。",
            "",
        ]
    )
    return "\n".join(lines)


def analyze_user_dir(user_dir: Path) -> tuple[Path, int, int]:
    resolved_user_dir = user_dir.expanduser().resolve()
    documents = read_corpus(resolved_user_dir)
    report = build_report(resolved_user_dir, documents)
    output_path = resolved_user_dir / OUTPUT_RELATIVE_PATH
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")
    return (
        output_path,
        len(documents),
        sum(document.char_count for document in documents),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="分析单个 Downloaded/user_* 作者目录中的全部ASR文稿，生成风格说明文档。"
    )
    parser.add_argument(
        "--user-dir",
        type=Path,
        required=True,
        help="单个作者目录；只读取其中的 asr/post/*.txt。",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        output_path, document_count, total_chars = analyze_user_dir(args.user_dir)
    except AnalysisError as exc:
        raise SystemExit(str(exc)) from exc
    print(
        f"AUTHOR_STYLE_REPORT_WRITTEN: {output_path}\n"
        f"TRANSCRIPTS: {document_count}\n"
        f"TOTAL_CHARS: {total_chars}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
