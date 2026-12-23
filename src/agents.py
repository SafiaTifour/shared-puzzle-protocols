"""Prompt templates, strict JSON schemas and structured-call helpers for the Shared Puzzle protocols."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_DIR = ROOT / "prompts"
LETTERS = ["A", "B", "C", "D"]

MAX_TOKENS = {
    "oracle": 400,
    "solo": 350,
    "p1_debate": 350,
    "p2_confidence": 350,
    "p3_facts": 450,
    "p3_synthesis": 350,
}


def _load(name):
    return (PROMPT_DIR / name).read_text(encoding="utf-8")


PROMPTS = {
    "solo": _load("solo.txt"),
    "oracle": _load("oracle.txt"),
    "p1_debate": _load("p1_debate.txt"),
    "p2_confidence": _load("p2_confidence.txt"),
    "p3_facts": _load("p3_facts.txt"),
    "p3_synthesis": _load("p3_synthesis.txt"),
}

_LETTER = {"type": "string", "enum": LETTERS}

SCHEMAS = {
    "oracle": {
        "type": "object",
        "properties": {"conclusion": _LETTER, "rationale": {"type": "string"}},
        "required": ["conclusion", "rationale"],
        "additionalProperties": False,
    },
    "solo": {
        "type": "object",
        "properties": {"conclusion": _LETTER, "rationale": {"type": "string"}},
        "required": ["conclusion", "rationale"],
        "additionalProperties": False,
    },
    "p1_debate": {
        "type": "object",
        "properties": {"message": {"type": "string"}, "current_answer": _LETTER},
        "required": ["message", "current_answer"],
        "additionalProperties": False,
    },
    "p2_confidence": {
        "type": "object",
        "properties": {
            "conclusion": _LETTER,
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "raw_rationale": {"type": "string"},
        },
        "required": ["conclusion", "confidence", "raw_rationale"],
        "additionalProperties": False,
    },
    "p3_facts": {
        "type": "object",
        "properties": {
            "extracted_facts": {"type": "array", "items": {"type": "string"}},
            "conclusion": {"type": "null"},
        },
        "required": ["extracted_facts", "conclusion"],
        "additionalProperties": False,
    },
    "p3_synthesis": {
        "type": "object",
        "properties": {"reasoning": {"type": "string"}, "conclusion": _LETTER},
        "required": ["reasoning", "conclusion"],
        "additionalProperties": False,
    },
}


def question_block(puzzle):
    lines = [f"Question: {puzzle['question']}", "Options:"]
    for letter in LETTERS:
        lines.append(f"({letter}) {puzzle['options'][letter]}")
    return "\n".join(lines)


def card_block(card):
    return (
        f"- source: {card['source']}\n"
        f"- reliability status: {card['status']}\n"
        f"- timestamp: {card['timestamp']}\n"
        f"- observation: {card['observation']}"
    )


def evidence_for(puzzle, regime, agent):
    card = puzzle["evidence"][regime][f"agent_{agent}"]
    return "Your private evidence card:\n" + card_block(card)


def both_evidence(puzzle, regime):
    c1 = puzzle["evidence"][regime]["agent_1"]
    c2 = puzzle["evidence"][regime]["agent_2"]
    return "Evidence card 1:\n" + card_block(c1) + "\n\nEvidence card 2:\n" + card_block(c2)


def _validate(parsed, kind):
    if not isinstance(parsed, dict):
        return "response is not a JSON object"
    if kind in ("oracle", "solo"):
        if parsed.get("conclusion") not in LETTERS:
            return f"invalid conclusion {parsed.get('conclusion')!r}"
    elif kind == "p1_debate":
        if parsed.get("current_answer") not in LETTERS:
            return f"invalid current_answer {parsed.get('current_answer')!r}"
        if not isinstance(parsed.get("message"), str) or not parsed["message"].strip():
            return "empty message"
    elif kind == "p2_confidence":
        if parsed.get("conclusion") not in LETTERS:
            return f"invalid conclusion {parsed.get('conclusion')!r}"
        c = parsed.get("confidence")
        if not isinstance(c, (int, float)) or isinstance(c, bool) or not (0 <= float(c) <= 1):
            return f"invalid confidence {c!r}"
    elif kind == "p3_facts":
        facts = parsed.get("extracted_facts")
        if not isinstance(facts, list) or not any(isinstance(x, str) and x.strip() for x in facts):
            return "extracted_facts missing or empty"
        if parsed.get("conclusion") is not None:
            return f"conclusion must be null in fact-extraction round, got {parsed.get('conclusion')!r}"
    elif kind == "p3_synthesis":
        if parsed.get("conclusion") not in LETTERS:
            return f"invalid conclusion {parsed.get('conclusion')!r}"
        if not isinstance(parsed.get("reasoning"), str) or not parsed["reasoning"].strip():
            return "empty reasoning"
    else:
        return f"unknown kind {kind}"
    return None


def ask(client, kind, user_prompt, agent_label=None):
    """One structured call. Returns dict with ok/parsed/raw/usage/error."""
    system = PROMPTS[kind].format(agent_label=agent_label or "") if agent_label else PROMPTS[kind]
    fmt = {"type": "json_schema", "json_schema": {"name": kind, "schema": SCHEMAS[kind], "strict": True}}
    r = client.chat(system, user_prompt, max_tokens=MAX_TOKENS[kind], response_format=fmt)
    out = {
        "ok": False,
        "kind": kind,
        "parsed": None,
        "raw_content": r["content"],
        "prompt_tokens": r["prompt_tokens"],
        "completion_tokens": r["completion_tokens"],
        "attempts": r["attempts"],
        "latency_s": r["latency_s"],
        "error": None,
        "error_kind": None,
    }
    if not r["ok"]:
        out["error"] = r["error"]
        out["error_kind"] = "api_error"
        return out
    try:
        parsed = json.loads(r["content"])
    except Exception as exc:
        out["error"] = {"type": type(exc).__name__, "message": f"JSON decode failed: {exc}"}
        out["error_kind"] = "parsing_error"
        return out
    problem = _validate(parsed, kind)
    if problem:
        out["error"] = {"type": "ValidationError", "message": problem}
        out["error_kind"] = "parsing_error"
        return out
    out["ok"] = True
    out["parsed"] = parsed
    return out
