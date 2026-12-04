"""سجل أفكار ودروس كل وكيل.
- thoughts.jsonl : كل فكرة/قرار مع السبب.
- lessons.json   : دروس منظّمة (نص + قاعدة يقدر الكود يطبقها).
- lessons.md     : نفس الدروس بالعربي للقراءة.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from config import AGENTS_DIR, MARKET_LESSONS


class Journal:
    def __init__(self, agent: str, team: str = "main"):
        self.agent = agent
        self.dir = AGENTS_DIR / team / agent
        self.dir.mkdir(parents=True, exist_ok=True)
        self.thoughts_path = self.dir / "thoughts.jsonl"
        self.lessons_path = self.dir / "lessons.json"
        self.lessons_md = self.dir / "lessons.md"
        self.enabled = True

    # ---------- أفكار ----------
    def think(self, text: str, **ctx):
        if not self.enabled:
            return
        rec = {"ts": ctx.pop("ts", datetime.now(timezone.utc).isoformat()), "agent": self.agent,
               "thought": text, **ctx}
        with self.thoughts_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    # ---------- دروس ----------
    def lessons(self) -> list[dict]:
        if self.lessons_path.exists():
            return json.loads(self.lessons_path.read_text(encoding="utf-8"))
        return []

    def add_lesson(self, text: str, rule: dict | None = None, trade_id: str | None = None, ts=None):
        ls = self.lessons()
        # لا نكرر نفس القاعدة — نزيد عدد مرات تأكيدها
        for l in ls:
            if rule and l.get("rule") == rule:
                l["confirmations"] = l.get("confirmations", 1) + 1
                l.setdefault("trades", []).append(trade_id)
                break
        else:
            ls.append({"ts": str(ts or datetime.now(timezone.utc).isoformat()), "text": text,
                       "rule": rule, "confirmations": 1, "trades": [trade_id]})
        self.lessons_path.write_text(json.dumps(ls, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        md = [f"# دروس {self.agent}\n"]
        for i, l in enumerate(ls, 1):
            md.append(f"{i}. {l['text']}  (تأكدت {l['confirmations']} مرة)")
        self.lessons_md.write_text("\n".join(md) + "\n", encoding="utf-8")

    def active_rules(self, min_confirmations: int = 2) -> list[dict]:
        """القاعدة ما تتفعّل إلا إذا تكررت (علشان ما نتعلم من صدفة وحدة)."""
        return [l["rule"] for l in self.lessons() if l.get("rule") and l.get("confirmations", 1) >= min_confirmations]


def market_rules() -> list[dict]:
    """القواعد المنظّمة من market_lessons.md (بين علامتي RULES)."""
    if not MARKET_LESSONS.exists():
        return []
    txt = MARKET_LESSONS.read_text(encoding="utf-8")
    if "<!--RULES" not in txt:
        return []
    block = txt.split("<!--RULES", 1)[1].split("RULES-->", 1)[0]
    return json.loads(block)
