#!/usr/bin/env python3
"""Bilingual NoFluff prose linter for Chinese and English (.md, .tex, .html, .txt).

Reports punctuation, possible hype, and defensive contrasts
('rather than', 'does not by itself', '不是…而是'), file-level 'rather than' density,
filler amplifiers, bureaucratic clichés, decorative metaphors, formulaic section
roadmaps, TOC-style contribution bullets, wall-to-wall bold lead-in blocks,
run-on multi-clause sentences, body-caption repetition, and cross-paragraph
verbatim disclaimer echoes as REVIEW hints requiring contextual judgment.
Style matches never fail the default invocation. Explicit --strict opts into
a style gate; it does not make these heuristics semantic or factual checks.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from html.parser import HTMLParser
import pathlib
import re
import sys

# --- Chinese patterns ---
ZH_REVIEW_PUNCT = ("——", "·")

ZH_HYPE_AND_CLICHES = (
    "翻车", "暴跌", "暴涨", "暴增", "飙升", "狂飙", "塌方", "实锤", "硬核",
    "嘴硬", "惊艳", "天花板", "断崖", "雪崩", "崩盘", "颠覆", "史诗", "封神",
    "吊打", "遥遥领先", "核弹", "王炸", "震撼", "炸裂", "无敌", "血洗", "碾压",
    "起飞", "卷王", "大杀器", "神仙", "降维打击", "一骑绝尘", "井喷", "白给",
    "打脸", "惨败", "血亏", "真香", "神器", "炸锅", "拉跨", "拉胯", "秒杀",
    "赋能", "抓手", "重塑格局", "横扫", "完爆", "大跌眼镜", "出圈", "破防",
    "护城河", "惨烈", "终极", "痛点", "大放异彩", "神来之笔", "重塑", "离谱",
    "亮眼", "极致", "铁律", "秘诀", "致命", "飞轮", "炼丹", "拉满", "保姆级",
    "堵死", "胜负手", "天价", "里程碑",
)

ZH_DECORATIVE_METAPHORS = (
    "银弹", "杀手锏", "数据矿藏", "起手式", "像锚一样", "硬币的另一面",
    "钻空子", "拍脑袋", "走捷径", "卡死", "死磕", "赌注", "黄金范式",
    "把裂缝补上", "从错误里爬出来", "喧宾夺主", "免费午餐", "把成本抹掉",
    "最大卖点", "撑场面", "自断手腕",
)

ZH_FILLER_AMPLIFIERS = (
    "值得注意的是", "需要指出的是", "毫无疑问", "不言而喻", "众所周知",
    "显而易见", "极度", "极其", "毫不犹豫", "非常实在", "颇为反直觉",
    "极大程度", "根本性地", "彻底", "极具启发",
)

ZH_BUREAUCRATIC_AND_JARGON = (
    "统筹研究", "完整研究体系", "有机整体", "奠定坚实基础", "收官",
    "从应用需求与科学意义看", "从理论价值与实践意义看", "提供可靠支撑",
    "提供有力支撑", "互为补充", "在此基础上进一步", "前期已积累",
    "已积累一定基础", "取得了一定进展", "三个递进特点", "拓展验证于",
    "草稿就绪", "失误可分性", "解耦门控", "后续益害",
)

QUANLIANLU_CLICHE_RE = re.compile(
    r"打通[^，。；\n]{0,16}全链路|全链路(?!延迟|追踪|监控|压测|日志|耗时|测试|调用|加密|观测)"
)

ZH_FALSE_CONTRAST_RE = re.compile(
    r"(?:不是|并非|不只是|不仅是|不再是)[^，。；]{2,26}[，,]\s*(?:而是|更是)"
)

ZH_SHORT_LABEL_RE = re.compile(
    r"^\s*(?:[-*•]\s+|\d+\.\s+)?(?:\*\*)?([\u4e00-\u9fff]{1,3})(?:\*\*)?[：:]\s*\S"
)

# --- English & LaTeX patterns ---
EN_HYPE_RE = re.compile(
    r"\b(?:"
    r"groundbreaking|paradigm-shifting|game-changing|revolutionary|unprecedented|"
    r"silver bullet|goldmine|north star|skyrocket(?:s|ed|ing)?|plummet(?:s|ed|ing)?|"
    r"battle-tested|best-in-class|world-class"
    r")\b",
    re.IGNORECASE,
)

EN_FILLER_AND_CLICHE_RE = re.compile(
    r"\b(?:"
    r"it is worth noting(?: that)?|it is important to note(?: that)?|"
    r"needless to say|it goes without saying|undeniably|"
    r"plays? a (?:pivotal|crucial|vital|paramount) role|"
    r"paves? the way for|holistic framework|seamless(?:ly)? integrat(?:e|es|ed|ing|ion)|"
    r"delve(?:s|d)? into|testament to|a tapestry of|bridge(?:s|d|ing)? the chasm"
    r")\b"
    r"|(?:^|[.!?]\s+)(?:Crucially|Notably|Importantly|Remarkably|Interestingly),",
    re.IGNORECASE,
)

EN_DEFENSIVE_CONTRAST_RE = re.compile(
    r"\b(?:"
    r"rather than|"
    r"does not by itself|do not by themselves|"
    r"should not be interpreted as|is not intended to|"
    r"not merely\s+[^.!?;]{1,60}?\s+but"
    r")\b",
    re.IGNORECASE,
)

ROADMAP_CLAUSE_RE = re.compile(
    r"\b(?:Section|Appendix)[~\s]+(?:<REF>|[A-Z0-9]+(?:\.[0-9]+)*)\s+"
    r"(?:organizes|introduces|defines|describes|formalizes|specifies|assesses|"
    r"evaluates|summarizes|dissects|establishes|interprets|presents|details|"
    r"reviews|provides|documents)\b"
    r"|\bin\s+Sections?[~\s]+(?:<REF>|[0-9]+(?:\.[0-9]+)*)\b",
    re.IGNORECASE,
)

TOC_CONTRIB_RE = re.compile(
    r"(?:^|[.!?]\s+)(?:Described|Formalized|Detailed|Introduced|Presented|Discussed)\s+in\s+Sections?\b"
    r"|如第\s*[一二三四五六七八九\d]+\s*[章节]所述",
)

MD_BOLD_LEAD_RE = re.compile(r"^\s*\*\*([^*]{2,55}?[.!?:：])\*\*\s+\S")

# Prose em-dash: Unicode '—' or LaTeX triple-hyphen '---' (including unspaced word---word)
EN_EMDASH_RE = re.compile(r"—|(?<!-)---(?!-)")

QUOTED_SPAN_RE = re.compile(
    r"「[^」]*」|『[^』]*』|“[^”]*”|(?<![A-Za-z0-9])\"[^\"\n]{1,120}\"(?![A-Za-z0-9])"
)

LIST_ITEM_START_RE = re.compile(r"^\s*(?:[-*•]\s+|\d+\.\s+|\\item(?:\[[^\]]*\])?\s*)")
ZH_SENT_SPLIT_RE = re.compile(r"[。！？；!?]")
EN_SENT_SPLIT_RE = re.compile(r"(?<![A-Z][a-z])(?<!\bvs)(?<!\be\.g)(?<!\bi\.e)(?<!\bSec)(?<!\bFig)(?<!\bEq)(?<!\bApp)(?<!\bal)[.!?]+(?=\s+[A-Z<\(]|$)")
YAML_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:")

TEX_SKIP_ENVS = {
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "math", "displaymath", "verbatim",
    "lstlisting", "minted", "thebibliography", "tikzpicture", "pgfpicture",
}
TEX_TABLE_ENVS = {"tabular", "tabular*", "tabularx", "longtable", "array"}

TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*$")
TEX_ENV_RE = re.compile(r"\\(begin|end)\{([^}]+)\}")
TEX_CODE_CMD_RE = re.compile(r"\\(?:code|texttt|nolinkurl|url)\{([^{}]*)\}")
TEX_REF_CMD_RE = re.compile(r"\\(?:C?ref|autoref|eqref)\{([^{}]*)\}")
TEX_DROP_CMD_RE = re.compile(
    r"\\(?:cite[a-zA-Z*]*|label|includegraphics(?:\[[^\]]*\])?|input|include|"
    r"bibliography(?:style)?|Needspace|FloatBarrier|clearpage|newpage|"
    r"captionsetup|setlength|renewcommand|rowcolor|addlinespace|vspace|hspace)\*?"
    r"(?:\[[^\]]*\])?(?:\{[^{}]*\})*"
)
TEX_INLINE_MATH_RE = re.compile(r"(?<!\\)\$[^$]+?(?<!\\)\$|\\\([^\)]*?\\\)|\\\[[^\]]*?\\\]")
TEX_SECTION_RE = re.compile(r"\\(?:sub)*section\*?\{")
TEX_PARAGRAPH_CMD_RE = re.compile(r"\\paragraph\*?\{([^{}]*)\}")

DISTINCTIVE_NUM_RE = re.compile(
    r"(?:(?<![A-Za-z0-9.\-])[-+]?\d+\.\d+%?|(?<![A-Za-z0-9.\-])\+\d+%?|\b\d{2,3}%|\b\d{3,}\b)"
)
COMMON_TRIVIAL_NUMS = {"80%", "90%", "95%", "99%", "100%", "0.0", "0.5", "1.0", "0.10", "0.50", "0.90", "2024", "2025", "2026"}


class _HTMLBodyExtractor(HTMLParser):
    SKIP_TAGS = {"script", "style", "pre", "code"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.in_body = False
        self.chunks: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self.in_body = True
        self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.stack:
            idx = len(self.stack) - 1 - self.stack[::-1].index(tag)
            self.stack = self.stack[:idx]

    def handle_data(self, data: str) -> None:
        if self.in_body and not any(t in self.SKIP_TAGS for t in self.stack):
            if data.strip():
                self.chunks.append((self.getpos()[0], data))


def _detect_yaml_frontmatter_end(raw_lines: list[str]) -> int:
    if not raw_lines or raw_lines[0].strip() != "---":
        return 0
    has_yaml_key = False
    max_scan = min(len(raw_lines), 45)
    for i in range(1, max_scan):
        line = raw_lines[i]
        stripped = line.strip()
        if stripped in {"---", "..."}:
            return (i + 1) if has_yaml_key else 0
        if not stripped or stripped.startswith("#"):
            if line.startswith("# "):
                return 0
            continue
        if line[0].isspace() or stripped.startswith("- "):
            if not has_yaml_key:
                return 0
            continue
        if YAML_KEY_RE.match(line):
            has_yaml_key = True
        else:
            return 0
    return 0


def _extract_braced_blocks(text: str, cmd: str) -> list[tuple[int, str]]:
    """Extract balanced {...} argument of \\cmd{...} with 1-based line numbers."""
    results: list[tuple[int, str]] = []
    pattern = re.compile(r"\\" + re.escape(cmd) + r"\*?(?:\[[^\]]*\])?\{")
    for m in pattern.finditer(text):
        start_lineno = text.count("\n", 0, m.start()) + 1
        i = m.end()
        depth = 1
        chars: list[str] = []
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == "\\" and i + 1 < len(text):
                chars.append(ch)
                chars.append(text[i + 1])
                i += 2
                continue
            if ch == "{":
                depth += 1
                chars.append(ch)
            elif ch == "}":
                depth -= 1
                if depth > 0:
                    chars.append(ch)
            else:
                chars.append(ch)
            i += 1
        if depth == 0:
            results.append((start_lineno, "".join(chars)))
    return results


def _clean_tex_prose(s: str) -> str:
    # Unwrap simple numeric math literals like $98.3\%$ or $+11.5$ before masking formulas
    s = re.sub(r"(?<!\\)\$\s*([+-]?\d+(?:\.\d+)?(?:\\%)?)\s*(?<!\\)\$", r" \1 ", s)
    s = TEX_INLINE_MATH_RE.sub(" <MATH> ", s)
    s = re.sub(r"\\(?:begin|end)\{[^{}]*\}(?:\[[^\]]*\])?(?:\{[^{}]*\})*", " ", s)
    s = TEX_CODE_CMD_RE.sub(" <CODE> ", s)
    s = TEX_REF_CMD_RE.sub("<REF>", s)
    s = re.sub(r"\\href\{[^{}]*\}\{([^{}]*)\}", r"\1", s)
    s = TEX_DROP_CMD_RE.sub(" ", s)
    # Unwrap common formatting macros repeatedly for simple nesting
    for _ in range(3):
        s = re.sub(r"\\(?:textbf|textit|emph|textrm|textsc|underline)\{([^{}]*)\}", r"\1", s)
    s = s.replace("~", " ").replace("\\&", "&").replace("\\%", "%").replace("\\$", "$")
    s = re.sub(r"\\[a-zA-Z@]+\*?(?:\[[^\]]*\])?", " ", s)
    s = s.replace("{", "").replace("}", "")
    return s


def _parse_tex_file(
    text: str,
) -> tuple[
    list[tuple[int, str]],
    list[tuple[int, str, bool]],
    list[tuple[int, str]],
    list[tuple[int, list[bool]]],
]:
    """Return (lines, paragraphs(lineno, text, is_bold_lead), captions, section_para_flags)."""
    raw_lines = text.splitlines()
    # Strip comments line by line first
    nocomment_lines = [TEX_COMMENT_RE.sub("", l) for l in raw_lines]
    joined_nocomment = "\n".join(nocomment_lines)
    captions = [
        (ln, " ".join(_clean_tex_prose(cap).split()))
        for ln, cap in _extract_braced_blocks(joined_nocomment, "caption")
    ]

    start_idx = 0
    for i, l in enumerate(nocomment_lines):
        if "\\begin{document}" in l:
            start_idx = i + 1
            break

    env_stack: list[str] = []
    out_lines: list[tuple[int, str]] = []
    paragraphs: list[tuple[int, str, bool]] = []
    section_para_flags: list[tuple[int, list[bool]]] = []
    cur_sec_start = 1
    cur_sec_flags: list[bool] = []

    cur_para_start = 0
    cur_para_parts: list[str] = []
    cur_para_bold = False

    def flush_para() -> None:
        nonlocal cur_para_start, cur_para_bold
        if cur_para_parts:
            joined = " ".join(" ".join(cur_para_parts).split())
            if joined and len(joined) > 3:
                paragraphs.append((cur_para_start, joined, cur_para_bold))
                cur_sec_flags.append(cur_para_bold)
            cur_para_parts.clear()
            cur_para_start = 0
            cur_para_bold = False

    def flush_sec(new_lineno: int) -> None:
        nonlocal cur_sec_start, cur_sec_flags
        flush_para()
        if cur_sec_flags:
            section_para_flags.append((cur_sec_start, cur_sec_flags))
        cur_sec_start = new_lineno
        cur_sec_flags = []

    in_caption_depth = 0
    for idx in range(start_idx, len(nocomment_lines)):
        lineno = idx + 1
        line = nocomment_lines[idx]
        stripped = line.strip()

        # Update environment stack
        for m in TEX_ENV_RE.finditer(line):
            action, env = m.group(1), m.group(2)
            if action == "begin":
                if env in {"itemize", "enumerate", "description", "figure", "figure*", "table", "table*"}:
                    flush_para()
                env_stack.append(env)
            elif action == "end":
                if env in {"itemize", "enumerate", "description", "figure", "figure*", "table", "table*"}:
                    flush_para()
                if env in env_stack:
                    pos = len(env_stack) - 1 - env_stack[::-1].index(env)
                    env_stack = env_stack[:pos]

        if any(e in TEX_SKIP_ENVS for e in env_stack) or any(e in TEX_TABLE_ENVS for e in env_stack):
            flush_para()
            continue

        # Skip lines inside \caption{...} for body paragraphs (captions are checked via `captions`)
        if in_caption_depth > 0:
            for ch in line:
                if ch == "{":
                    in_caption_depth += 1
                elif ch == "}":
                    in_caption_depth -= 1
                    if in_caption_depth == 0:
                        break
            continue
        if "\\caption" in line:
            flush_para()
            # Track multi-line caption brace balance
            pos = line.find("\\caption")
            sub = line[pos:]
            brace_open = sub.find("{")
            if brace_open != -1:
                depth = 0
                for ch in sub[brace_open:]:
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            break
                if depth > 0:
                    in_caption_depth = depth
            continue

        if not stripped:
            flush_para()
            continue

        if TEX_SECTION_RE.search(line):
            flush_sec(lineno)
            continue

        pm = TEX_PARAGRAPH_CMD_RE.search(line)
        if pm:
            flush_para()
            cur_para_start = lineno
            cur_para_bold = True
            rest = TEX_PARAGRAPH_CMD_RE.sub("", line, count=1)
            cleaned_rest = _clean_tex_prose(rest).strip()
            if cleaned_rest:
                cur_para_parts.append(cleaned_rest)
            out_lines.append((lineno, _clean_tex_prose(pm.group(1) + " " + rest)))
            continue

        if re.match(r"^\s*\\item\b", line):
            flush_para()
            cur_para_start = lineno
            cleaned = _clean_tex_prose(re.sub(r"^\s*\\item(?:\[[^\]]*\])?\s*", "", line))
            if cleaned.strip():
                cur_para_parts.append(cleaned.strip())
                out_lines.append((lineno, cleaned))
            continue

        # Check standalone \textbf{Lead-in.} at start of new paragraph
        if not cur_para_parts and re.match(r"^\s*\\textbf\{[^{}]{2,65}[.?:]\}", line):
            cur_para_bold = True

        cleaned = _clean_tex_prose(line)
        if cleaned.strip():
            out_lines.append((lineno, cleaned))
            if not cur_para_parts:
                cur_para_start = lineno
            cur_para_parts.append(cleaned.strip())

    flush_sec(len(nocomment_lines) + 1)
    # Also lint captions as prose lines so em-dashes / hype inside captions are caught
    for cap_ln, cap_txt in captions:
        out_lines.append((cap_ln, cap_txt))
    out_lines.sort(key=lambda x: x[0])
    return out_lines, paragraphs, captions, section_para_flags


def _iter_lines_and_paragraphs(
    path: pathlib.Path,
) -> tuple[
    list[tuple[int, str]],
    list[tuple[int, str, bool]],
    list[tuple[int, str]],
    list[tuple[int, list[bool]]],
]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    suffix = path.suffix.lower()
    if suffix == ".tex":
        return _parse_tex_file(text)

    if suffix in {".html", ".htm"}:
        parser = _HTMLBodyExtractor()
        parser.feed(text)
        paras = [(ln, ch, False) for ln, ch in parser.chunks]
        return parser.chunks, paras, [], []

    raw_lines = text.splitlines()
    fm_end = _detect_yaml_frontmatter_end(raw_lines)

    out_lines: list[tuple[int, str]] = []
    paragraphs: list[tuple[int, str, bool]] = []
    section_para_flags: list[tuple[int, list[bool]]] = []
    cur_sec_start = 1
    cur_sec_flags: list[bool] = []

    cur_para_start = 0
    cur_para_parts: list[str] = []
    cur_para_bold = False

    def flush_para() -> None:
        nonlocal cur_para_start, cur_para_bold
        if cur_para_parts:
            sep = " " if any(ord(c) < 128 and c.isalpha() for p in cur_para_parts for c in p) else ""
            joined = sep.join(cur_para_parts)
            paragraphs.append((cur_para_start, joined, cur_para_bold))
            cur_sec_flags.append(cur_para_bold)
            cur_para_parts.clear()
            cur_para_start = 0
            cur_para_bold = False

    def flush_sec(new_ln: int) -> None:
        nonlocal cur_sec_start, cur_sec_flags
        flush_para()
        if cur_sec_flags:
            section_para_flags.append((cur_sec_start, cur_sec_flags))
        cur_sec_start = new_ln
        cur_sec_flags = []

    in_fence = False
    for idx, line in enumerate(raw_lines, 1):
        if idx <= fm_end:
            continue
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_para()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not stripped:
            flush_para()
            continue

        cleaned = re.sub(r"`[^`]+`", " <CODE> ", line)
        cleaned = re.sub(r"\$[^$\n]+\$", " <MATH> ", cleaned)
        lstripped = cleaned.lstrip()
        if lstripped.startswith("#"):
            flush_sec(idx)
            continue
        if lstripped.startswith(("|", ">")) or stripped in {"---", "***", "___"}:
            flush_para()
            continue

        out_lines.append((idx, cleaned))

        if LIST_ITEM_START_RE.match(cleaned):
            flush_para()
            cur_para_start = idx
            cur_para_parts.append(LIST_ITEM_START_RE.sub("", cleaned, count=1).strip())
        else:
            if not cur_para_parts:
                cur_para_start = idx
                if MD_BOLD_LEAD_RE.match(cleaned):
                    cur_para_bold = True
            cur_para_parts.append(cleaned.strip())

    flush_sec(len(raw_lines) + 1)
    return out_lines, paragraphs, [], section_para_flags


def _strip_quotes(text: str) -> str:
    return QUOTED_SPAN_RE.sub("", text)


def _norm_en_words(text: str) -> list[str]:
    cleaned = re.sub(r"<(?:MATH|CODE|REF)>", " ", text)
    return re.findall(r"[a-z]{2,}", cleaned.lower())


def _distinctive_nums(text: str) -> set[str]:
    nums = set(DISTINCTIVE_NUM_RE.findall(text))
    return {n for n in nums if n not in COMMON_TRIVIAL_NUMS}


def lint_file(
    path: pathlib.Path,
    include_quoted: bool = True,
) -> tuple[list[str], list[tuple[pathlib.Path, int, str]]]:
    advisory: list[str] = []
    lines, paragraphs, captions, section_para_flags = _iter_lines_and_paragraphs(path)

    consecutive_labels: list[tuple[int, str, str]] = []

    def flush_labels() -> None:
        if len(consecutive_labels) >= 2:
            first_ln = consecutive_labels[0][0]
            labels = "/".join(lbl for _, lbl, _ in consecutive_labels[:4])
            preview = consecutive_labels[0][2]
            advisory.append(
                f"{path}:{first_ln} [label-colon:{labels} ({len(consecutive_labels)} lines)] {preview}"
            )
        consecutive_labels.clear()

    for lineno, text in lines:
        if text.startswith("__TOC_CONTRIB__ "):
            raw_preview = " ".join(text.replace("__TOC_CONTRIB__ ", "").split())[:100]
            advisory.append(f"{path}:{lineno} [toc-contribution] {raw_preview}")
            continue

        snippet = " ".join(text.split())[:100]
        unquoted = _strip_quotes(text)

        # Punctuation can be legitimate; flag for contextual review only.
        for p in ZH_REVIEW_PUNCT:
            if p in unquoted:
                advisory.append(f"{path}:{lineno} [punct:{p}] {snippet}")
            elif include_quoted and p in text:
                advisory.append(f"{path}:{lineno} [quoted-punct:{p}] {snippet}")

        # English / LaTeX prose em-dashes
        em_unq = EN_EMDASH_RE.search(unquoted)
        if em_unq:
            advisory.append(f"{path}:{lineno} [punct:{em_unq.group(0)}] {snippet}")
        elif include_quoted:
            em_q = EN_EMDASH_RE.search(text)
            if em_q:
                advisory.append(f"{path}:{lineno} [quoted-punct:{em_q.group(0)}] {snippet}")

        # Chinese hype & clichés
        for w in ZH_HYPE_AND_CLICHES:
            if w in unquoted:
                advisory.append(f"{path}:{lineno} [hype:{w}] {snippet}")
            elif include_quoted and w in text:
                advisory.append(f"{path}:{lineno} [quoted-hype:{w}] {snippet}")

        # English hype
        for m in EN_HYPE_RE.finditer(unquoted):
            advisory.append(f"{path}:{lineno} [hype:{m.group(0)}] {snippet}")

        for w in ZH_DECORATIVE_METAPHORS:
            if w in unquoted:
                advisory.append(f"{path}:{lineno} [metaphor:{w}] {snippet}")
            elif include_quoted and w in text:
                advisory.append(f"{path}:{lineno} [quoted-metaphor:{w}] {snippet}")

        for w in ZH_FILLER_AMPLIFIERS:
            if w in unquoted:
                advisory.append(f"{path}:{lineno} [filler:{w}] {snippet}")

        for w in ZH_BUREAUCRATIC_AND_JARGON:
            if w in unquoted:
                advisory.append(f"{path}:{lineno} [cliche:{w}] {snippet}")
            elif include_quoted and w in text:
                advisory.append(f"{path}:{lineno} [quoted-cliche:{w}] {snippet}")

        for m in QUANLIANLU_CLICHE_RE.finditer(unquoted):
            advisory.append(f"{path}:{lineno} [cliche:{m.group(0)}] {snippet}")

        for m in EN_FILLER_AND_CLICHE_RE.finditer(unquoted):
            advisory.append(f"{path}:{lineno} [filler:{m.group(0).strip()}] {snippet}")

        if TOC_CONTRIB_RE.search(unquoted):
            advisory.append(f"{path}:{lineno} [toc-contribution] {snippet}")

        # Consecutive Chinese short-label-colon lines
        if not text.lstrip().startswith(("#", "|", ">")):
            lm = ZH_SHORT_LABEL_RE.match(text)
            if lm:
                if consecutive_labels and lineno - consecutive_labels[-1][0] > 3:
                    flush_labels()
                consecutive_labels.append((lineno, lm.group(1), snippet))
            else:
                flush_labels()
        else:
            flush_labels()

    flush_labels()

    # Paragraph-level checks
    rather_than_count = 0
    first_rt_lineno = 1
    for para_lineno, para_text, _is_bold in paragraphs:
        unquoted_para = _strip_quotes(para_text)
        para_snippet = " ".join(para_text.split())[:100]

        for m in ZH_FALSE_CONTRAST_RE.finditer(unquoted_para):
            advisory.append(f"{path}:{para_lineno} [contrast:{m.group(0)}] {para_snippet}")

        for m in EN_DEFENSIVE_CONTRAST_RE.finditer(unquoted_para):
            matched = " ".join(m.group(0).split())
            if matched.lower() == "rather than":
                if rather_than_count == 0:
                    first_rt_lineno = para_lineno
                rather_than_count += 1
            advisory.append(f"{path}:{para_lineno} [contrast:{matched}] {para_snippet}")

        # Boilerplate section roadmap
        roadmap_hits = ROADMAP_CLAUSE_RE.findall(unquoted_para)
        if len(roadmap_hits) >= 2:
            advisory.append(
                f"{path}:{para_lineno} [roadmap-boilerplate:{len(roadmap_hits)} clauses] {para_snippet}"
            )

        # Chinese run-on sentences
        for sent in ZH_SENT_SPLIT_RE.split(unquoted_para):
            cjk_commas = sent.count("，")
            if len(sent.strip()) >= 115 and cjk_commas >= 5:
                sent_preview = " ".join(sent.strip().split())[:90]
                advisory.append(
                    f"{path}:{para_lineno} [run-on-zh:{len(sent.strip())}chars/{cjk_commas}commas] {sent_preview}"
                )

        # English run-on / noun-stacked sentences
        for sent in EN_SENT_SPLIT_RE.split(unquoted_para):
            en_words = _norm_en_words(sent)
            punct_breaks = sent.count(",") + sent.count(";")
            if len(en_words) >= 48 or (len(en_words) >= 38 and punct_breaks >= 4):
                sent_preview = " ".join(sent.strip().split())[:95]
                advisory.append(
                    f"{path}:{para_lineno} [run-on-en:{len(en_words)}words/{punct_breaks}breaks] {sent_preview}"
                )

    if rather_than_count >= 3:
        advisory.append(
            f"{path}:{first_rt_lineno} [contrast-density:{rather_than_count}x 'rather than' in file] "
            f"Rewrite definitions directly instead of defensive contrast chains."
        )

    # Lego-block bold lead-in walls within sections
    for sec_ln, flags in section_para_flags:
        if len(flags) >= 3 and sum(flags) >= 3 and (sum(flags) / len(flags)) >= 0.75:
            advisory.append(
                f"{path}:{sec_ln} [bold-lead-wall:{sum(flags)}/{len(flags)} paragraphs use bold lead-ins] "
                f"Merge into cohesive narrative prose; reserve bold lead-ins for true enumerations."
            )

    # Body-Caption echo check (within file)
    if captions and paragraphs:
        for cap_ln, cap_text in captions:
            cap_nums = _distinctive_nums(cap_text)
            cap_words = _norm_en_words(cap_text)
            cap_shingles = {
                " ".join(cap_words[i : i + 7]) for i in range(max(0, len(cap_words) - 6))
            }
            for para_ln, para_text, _ in paragraphs:
                if abs(para_ln - cap_ln) > 35:
                    continue
                shared_nums = sorted(cap_nums & _distinctive_nums(para_text))
                para_words = _norm_en_words(para_text)
                para_shingles = {
                    " ".join(para_words[i : i + 7]) for i in range(max(0, len(para_words) - 6))
                }
                shared_phrases = sorted(cap_shingles & para_shingles)
                if len(shared_nums) >= 3 or shared_phrases:
                    detail = (
                        f"phrase='{shared_phrases[0]}'"
                        if shared_phrases
                        else f"numbers={','.join(shared_nums[:5])}"
                    )
                    advisory.append(
                        f"{path}:{cap_ln} [caption-echo:body@{para_ln} {detail}] "
                        f"{cap_text[:85]}"
                    )
                    break

    para_records = [(path, ln, _strip_quotes(txt)) for ln, txt, _ in paragraphs]
    return advisory, para_records


def find_cross_paragraph_echoes(
    para_records: list[tuple[pathlib.Path, int, str]],
) -> list[str]:
    """Detect >=7-word English or >=16-char Chinese verbatim spans repeated across paragraphs."""
    echoes: list[str] = []
    seen_en: dict[str, tuple[pathlib.Path, int]] = {}
    best_by_pair: dict[tuple[str, int, str, int], tuple[pathlib.Path, int, pathlib.Path, int, str]] = {}

    for path, ln, text in para_records:
        words = _norm_en_words(text)
        i = 0
        while i <= len(words) - 7:
            span7 = " ".join(words[i : i + 7])
            prev = seen_en.get(span7)
            if prev is None:
                seen_en[span7] = (path, ln)
                i += 1
            else:
                prev_path, prev_ln = prev
                if prev_path == path and abs(ln - prev_ln) < 12:
                    i += 1
                    continue
                # Extend match greedily up to 14 words for a clean diagnostic snippet
                end_j = min(len(words), i + 12)
                full_span = " ".join(words[i:end_j])
                pair_key = (str(prev_path), prev_ln, str(path), ln)
                old = best_by_pair.get(pair_key)
                if old is None or len(full_span) > len(old[4]):
                    best_by_pair[pair_key] = (path, ln, prev_path, prev_ln, full_span)
                i += 4

        # Chinese clause echo (>=16 CJK chars)
        for clause in re.findall(r"[\u4e00-\u9fff]{16,}", text):
            key = clause[:18]
            prev = seen_en.get(key)
            if prev is None:
                seen_en[key] = (path, ln)
            else:
                prev_path, prev_ln = prev
                if prev_path == path and abs(ln - prev_ln) < 12:
                    continue
                pair_key = (str(prev_path), prev_ln, str(path), ln)
                if pair_key not in best_by_pair:
                    best_by_pair[pair_key] = (path, ln, prev_path, prev_ln, key + "…")

    for path, ln, prev_path, prev_ln, span in best_by_pair.values():
        echoes.append(f"{path}:{ln} [repeated-span:echoes {prev_path.name}:{prev_ln} '{span}']")

    return echoes


def collect_targets(paths: list[str]) -> list[pathlib.Path]:
    exts = {".md", ".markdown", ".tex", ".html", ".htm", ".txt"}
    targets: list[pathlib.Path] = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_file():
            targets.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in exts:
                    targets.append(child)
    return targets


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Suggest contextual style reviews for Chinese and English prose; no automatic quality judgment."
    )
    ap.add_argument("paths", nargs="+", help="Files or directories to check.")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Explicitly opt into a style gate: exit non-zero on any review hint.",
    )
    ap.add_argument(
        "--no-quoted",
        action="store_true",
        help="Suppress advisory matches that only occur inside quotation marks.",
    )
    args = ap.parse_args()

    targets = collect_targets(args.paths)
    if not targets:
        print("No matching files found.", file=sys.stderr)
        return 1

    total_advisory = 0
    all_paras: list[tuple[pathlib.Path, int, str]] = []

    for target in targets:
        advisory, para_records = lint_file(target, include_quoted=not args.no_quoted)
        all_paras.extend(para_records)
        total_advisory += len(advisory)
        for item in advisory:
            print("REVIEW   ", item)

    echoes = find_cross_paragraph_echoes(all_paras)
    total_advisory += len(echoes)
    for item in echoes:
        print("REVIEW   ", item)

    print(
        f"\nScanned {len(targets)} file(s): "
        f"{total_advisory} review hint(s). Matches require contextual judgment; "
        "counts do not measure writing quality."
    )
    if args.strict and total_advisory > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
