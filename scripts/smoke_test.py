#!/usr/bin/env python3
"""Dependency-free smoke tests for deal_room_audit.py."""

from __future__ import annotations

import json
from pathlib import Path

import deal_room_audit


ROOT = Path(__file__).resolve().parents[1]


def run() -> None:
    segments, source = deal_room_audit.parse_input(str(ROOT / "assets" / "demo-transcript.txt"))
    result = deal_room_audit.analyze(segments, source)
    assert len(segments) == 6
    assert result["meta"]["version"] == "1.0.0"
    assert result["verdict"]["concession_leak_count"] >= 2
    assert result["verdict"]["pressure_alarm_count"] >= 1
    assert result["verdict"]["walkaway_integrity"] >= 25
    assert any(item["owner"] == "王磊" for item in result["actions"])
    assert any(row["authorization_signals"] for row in result["deal_ledger"])
    assert "强势交易桌规则初筛" in deal_room_audit.render_markdown(result)

    nested = {"payload": [{"speaker_name": "甲", "text": "如果本周签约，我方可优惠5%", "start": "10:00"}]}
    parsed = deal_room_audit.extract_json_segments(nested)
    assert parsed[0].speaker == "甲"
    assert parsed[0].timestamp == "10:00"
    json.dumps(result, ensure_ascii=False)
    print("deal-room smoke test passed")


if __name__ == "__main__":
    run()

