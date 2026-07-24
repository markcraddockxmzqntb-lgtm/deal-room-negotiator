#!/usr/bin/env python3
"""Offline audit of leverage, concessions, pressure and commitments in negotiations."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


VERSION = "1.0.0"
TEXT_KEYS = ("text", "content", "sentence", "paragraph_text", "transcript", "words")
SPEAKER_KEYS = ("speaker_name", "speaker", "user_name", "username", "name")
TIME_KEYS = ("timestamp", "start_time", "start", "time", "offset")

CONCESSION_TERMS = (
    "打折", "折扣", "降价", "免费", "赠送", "送", "延期", "延长账期", "免除", "加量", "增配",
    "九折", "八折", "七折", "可以让", "优惠", "让步",
)
EXCHANGE_TERMS = ("如果", "只要", "前提", "换取", "作为交换", "相应地", "则", "同时需要", "条件是")
SCOPE_TERMS = ("仅限", "限于", "范围", "数量", "不超过", "最多", "本项目", "首批", "一次")
BATNA_TERMS = ("备选", "替代", "其他供应商", "其他客户", "不成交", "离场", "退出", "第二方案", "自行采购")
RESERVATION_TERMS = ("底线", "保留值", "最低", "最高", "不能低于", "不能超过", "红线")
EXIT_COST_TERMS = ("切换成本", "离场成本", "迁移成本", "延误成本", "试产成本", "机会成本")
AUTH_TERMS = ("审批", "授权", "权限", "签字", "可签", "超出", "需要我批准")
LEVERAGE_TERMS = ("排队", "独家", "唯一", "稀缺", "库存", "预算", "年度采购", "客户很多", "备选", "产能")
EVIDENCE_TERMS = ("报价", "合同", "订单", "邮件", "证明", "记录", "报表", "排期", "询价", "试产", "数据")
PRESSURE_TERMS = (
    "最后机会", "现在就", "永远不合作", "不签就", "没得谈", "必须今天", "立刻答应", "别浪费时间",
    "你们不配", "后果自负", "让你后悔", "只有今天",
)
COMMITMENT_TERMS = ("同意", "成交", "定了", "可以", "接受", "确认", "签", "承诺")
ACTION_TERMS = ("负责", "整理", "提交", "确认", "复核", "回复", "提供", "询价", "试产", "审批")

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|折|元|万元|亿元|天|周|月|年|家|个|份|小时)?")
DATE_RE = re.compile(
    r"(?:\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)|(?:\d{1,2}月\d{1,2}日)|"
    r"(?:今天|明天|后天|本周|下周|本月|月底)(?:\s*\d{1,2}(?::\d{2})?点?)?"
)
LINE_RE = re.compile(
    r"^\s*(?:\[(?P<timestamp>[^\]]+)\]\s*)?"
    r"(?:(?P<speaker>[^:：\n]{1,24})[:：])?\s*(?P<text>.+?)\s*$"
)
OWNER_RE = re.compile(
    r"(?:^|[，,。；;])(?:由|请)?\s*([\u4e00-\u9fffA-Za-z·]{2,8}?)(?="
    r"(?:今天|明天|后天|本周|下周|\d{1,2}月\d{1,2}日))"
    r"(?:今天|明天|后天|本周|下周|\d{1,2}月\d{1,2}日)(?:\d{1,2}(?::\d{2})?点?)?(?:前)?\s*"
    r"(?:负责|整理|提交|确认|复核|回复|提供|询价|试产|审批)"
)
OWNER_DIRECT_RE = re.compile(
    r"(?:由|请)\s*([\u4e00-\u9fffA-Za-z·]{2,8})\s*"
    r"(?:负责|整理|提交|确认|复核|回复|提供|询价|试产|审批)"
)
NEGATED_CONCESSION_RE = re.compile(r"(?:没|未|不)(?:有)?(?:谈过|同意|批准|确认|给|送|免费|优惠)")


@dataclass(frozen=True)
class Segment:
    index: int
    speaker: str
    text: str
    timestamp: str = ""


def _first(mapping: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and key in TIME_KEYS:
            return str(value)
    return ""


def extract_json_segments(value: Any) -> list[Segment]:
    rows: list[tuple[str, str, str]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            text = _first(node, TEXT_KEYS)
            if text:
                rows.append((_first(node, SPEAKER_KEYS) or "未知发言人", text, _first(node, TIME_KEYS)))
                return
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    return [Segment(i + 1, speaker, text, timestamp) for i, (speaker, text, timestamp) in enumerate(rows)]


def extract_text_segments(raw: str) -> list[Segment]:
    rows: list[Segment] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        match = LINE_RE.match(line)
        if match:
            rows.append(
                Segment(
                    len(rows) + 1,
                    (match.group("speaker") or "未知发言人").strip(),
                    match.group("text").strip(),
                    (match.group("timestamp") or "").strip(),
                )
            )
    if not rows and raw.strip():
        rows.append(Segment(1, "未知发言人", raw.strip()))
    return rows


def parse_input(path: str) -> tuple[list[Segment], str]:
    if path == "-":
        raw, source = sys.stdin.read(), "stdin"
    else:
        file = Path(path)
        raw, source = file.read_text(encoding="utf-8-sig"), file.name
    if raw.lstrip().startswith(("{", "[")):
        try:
            segments = extract_json_segments(json.loads(raw))
            if segments:
                return segments, source
        except json.JSONDecodeError:
            pass
    return extract_text_segments(raw), source


def _hits(text: str, terms: tuple[str, ...]) -> list[str]:
    return [term for term in terms if term in text]


def _owner(segment: Segment) -> str:
    for pattern in (OWNER_RE, OWNER_DIRECT_RE):
        match = pattern.search(segment.text)
        if match:
            return match.group(1)
    if segment.speaker != "未知发言人" and re.search(r"我(?:来|负责|会)", segment.text):
        if _hits(segment.text, ACTION_TERMS):
            return segment.speaker
    return ""


def analyze(segments: list[Segment], source: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []

    for segment in segments:
        text = segment.text
        numbers = NUMBER_RE.findall(text)
        concessions = _hits(text, CONCESSION_TERMS)
        exchanges = _hits(text, EXCHANGE_TERMS)
        scopes = _hits(text, SCOPE_TERMS)
        batna = _hits(text, BATNA_TERMS)
        reservation = _hits(text, RESERVATION_TERMS)
        exit_cost = _hits(text, EXIT_COST_TERMS)
        auth = _hits(text, AUTH_TERMS)
        leverages = _hits(text, LEVERAGE_TERMS)
        evidence = _hits(text, EVIDENCE_TERMS)
        pressures = _hits(text, PRESSURE_TERMS)
        commitments = _hits(text, COMMITMENT_TERMS)
        due_match = DATE_RE.search(text)
        expiry = bool(due_match)

        missing_concession = []
        if concessions and not NEGATED_CONCESSION_RE.search(text):
            if not exchanges:
                missing_concession.extend(("条件", "对价"))
            if not scopes:
                missing_concession.append("范围")
            if not expiry:
                missing_concession.append("有效期")

        action_terms = _hits(text, ACTION_TERMS)
        owner = _owner(segment)
        if action_terms:
            missing_action = []
            if not owner:
                missing_action.append("责任人")
            if not due_match:
                missing_action.append("期限")
            actions.append(
                {
                    "segment": segment.index,
                    "owner": owner or "未明确",
                    "due": due_match.group(0) if due_match else "未明确",
                    "signals": action_terms,
                    "missing": missing_action,
                    "text": text,
                }
            )

        rows.append(
            {
                **asdict(segment),
                "numbers": numbers,
                "concession_signals": concessions,
                "exchange_signals": exchanges,
                "scope_signals": scopes,
                "missing_concession_elements": missing_concession,
                "batna_signals": batna,
                "reservation_signals": reservation,
                "exit_cost_signals": exit_cost,
                "authorization_signals": auth,
                "leverage_signals": leverages,
                "evidence_signals": evidence,
                "leverage_proved": bool(leverages and (evidence or numbers)),
                "pressure_signals": pressures,
                "commitment_signals": commitments,
            }
        )

    leverage_rows = [row for row in rows if row["leverage_signals"]]
    proved_leverage = [row for row in leverage_rows if row["leverage_proved"]]
    leverage_credibility = round(100 * len(proved_leverage) / len(leverage_rows)) if leverage_rows else 0
    concession_leaks = sum(1 for row in rows if row["missing_concession_elements"])
    pressure_alarms = sum(len(row["pressure_signals"]) for row in rows)

    all_text = "\n".join(segment.text for segment in segments)
    walkaway_points = 0
    walkaway_points += 25 if any(term in all_text for term in BATNA_TERMS) else 0
    walkaway_points += 25 if any(term in all_text for term in RESERVATION_TERMS) else 0
    walkaway_points += 25 if any(term in all_text for term in EXIT_COST_TERMS) else 0
    walkaway_points += 25 if any(term in all_text for term in AUTH_TERMS) else 0

    commitments = [row for row in rows if row["commitment_signals"]]
    authorized = [row for row in rows if row["authorization_signals"]]
    if concession_leaks >= 2:
        status = "让步失衡"
    elif pressure_alarms and not walkaway_points:
        status = "压力下应暂停"
    elif commitments and authorized:
        status = "承诺待授权复核"
    elif commitments:
        status = "口头意向待落纸"
    else:
        status = "信息不足"

    return {
        "meta": {"version": VERSION, "source": source, "segments": len(segments)},
        "verdict": {
            "status": status,
            "leverage_credibility": leverage_credibility,
            "concession_leak_count": concession_leaks,
            "walkaway_integrity": walkaway_points,
            "pressure_alarm_count": pressure_alarms,
        },
        "actions": actions,
        "deal_ledger": rows,
        "notice": "规则初筛不判断动机、不保证成交；所有筹码、期限和承诺须回看原文并核验授权。",
    }


def _table(rows: list[list[Any]], headers: list[str]) -> str:
    safe = lambda value: str(value).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines.extend("| " + " | ".join(safe(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def render_markdown(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    lines = [
        "# 强势交易桌规则初筛",
        "",
        f"- 成交状态：**{verdict['status']}**",
        f"- 筹码可信度：**{verdict['leverage_credibility']} / 100**",
        f"- 让步泄漏：**{verdict['concession_leak_count']} 处**",
        f"- 退路完整度：**{verdict['walkaway_integrity']} / 100**",
        f"- 压力警报：**{verdict['pressure_alarm_count']} 次**",
        "",
        "## 交易账本",
        "",
        _table(
            [
                [
                    row["index"], row["speaker"],
                    "、".join(row["leverage_signals"]) or "-",
                    "、".join(row["concession_signals"]) or "-",
                    "、".join(row["missing_concession_elements"]) or "-",
                    "、".join(row["pressure_signals"]) or "-",
                    "、".join(row["commitment_signals"]) or "-",
                    row["text"],
                ]
                for row in result["deal_ledger"]
            ],
            ["段落", "发言人", "筹码", "让步", "缺失要素", "压力", "承诺", "原文"],
        ),
        "",
        "## 行动闭环",
        "",
    ]
    if result["actions"]:
        lines.append(
            _table(
                [[item["segment"], item["owner"], item["due"], "、".join(item["missing"]) or "完整", item["text"]] for item in result["actions"]],
                ["段落", "责任人", "期限", "缺口", "原文"],
            )
        )
    else:
        lines.append("未识别到行动项。")
    lines.extend(["", f"> {result['notice']}"])
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Offline negotiation meeting audit")
    parser.add_argument("--input", required=True, help="UTF-8 .txt/.md/.json path, or - for stdin")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", help="Optional output path")
    parser.add_argument("--version", action="version", version=VERSION)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        segments, source = parse_input(args.input)
    except (OSError, UnicodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    if not segments:
        print("input error: no usable transcript segments found", file=sys.stderr)
        return 2
    result = analyze(segments, source)
    output = json.dumps(result, ensure_ascii=False, indent=2) if args.format == "json" else render_markdown(result)
    if args.output:
        Path(args.output).write_text(output + "\n", encoding="utf-8")
    else:
        sys.stdout.write(output + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
