"""Export all task records of a run into a readable Markdown document and a flat CSV.

Usage:
    python scripts/export_detailed_records.py [--raw results/raw/run_<id>.jsonl]
        [--md results/detailed_records.md] [--csv results/all_tasks.csv]
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import evaluation  # noqa: E402

PROMPT_FILES = [
    ("solo", "prompts/solo.txt"),
    ("oracle", "prompts/oracle.txt"),
    ("p1_debate", "prompts/p1_debate.txt"),
    ("p2_confidence", "prompts/p2_confidence.txt"),
    ("p3_facts", "prompts/p3_facts.txt"),
    ("p3_synthesis", "prompts/p3_synthesis.txt"),
]


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def fmt_card(card):
    return (f"  - source: {card['source']}\n"
            f"  - reliability status: {card['status']}\n"
            f"  - timestamp: {card['timestamp']}\n"
            f"  - observation: {card['observation']}")


def usage_line(r):
    return (f"status `{r['execution_status']}` | calls {r.get('model_calls', 0)} | tokens "
            f"{r.get('prompt_tokens', 0)} prompt + {r.get('completion_tokens', 0)} completion = "
            f"{r.get('total_tokens', 0)} total | duration {r.get('duration_s', 0)} s")


def flip_line(pre, final, gt):
    pre_ok = pre == gt
    fin_ok = final == gt
    if pre_ok and fin_ok:
        kind = "kept correct (no flip)"
    elif not pre_ok and fin_ok:
        kind = "GOOD flip (wrong -> ground truth)"
    elif pre_ok and not fin_ok:
        kind = "BAD flip (ground truth -> wrong)"
    else:
        kind = "stayed wrong (no flip)"
    return f"pre-interaction `{pre}`, final `{final}`, ground truth `{gt}`: {kind}"


def record_heading(r):
    proto = r["protocol"]
    agent = "" if r.get("agent") is None else f", agent {r['agent']}"
    return f"### Record #{r['task_index']} — `{proto}` / `{r['regime']}`{agent}"


def render_record(r, puzzle, solo_lookup):
    gt = puzzle["ground_truth"]
    lines = [record_heading(r), "", usage_line(r), ""]
    proto = r["protocol"]
    if proto in ("oracle", "solo"):
        lines += [f"- Answer: `{r['answer']}` ({'correct' if r['correct'] else 'incorrect'})",
                  f"- Rationale: {r['rationale']}", ""]
    elif proto == "p1":
        for rd in r["rounds"]:
            for a in ("1", "2"):
                m = rd["messages"][a]
                lines += [f"- Round {rd['round']}, Agent {a}, current_answer `{m['current_answer']}`: {m['message']}",
                          f"  - call: {m['prompt_tokens']} prompt + {m['completion_tokens']} completion tokens, "
                          f"{m['attempts']} attempt(s), {m['latency_s']} s"]
        lines += ["",
                  f"- Final answers: Agent 1 `{r['final_answers']['1']}`, Agent 2 `{r['final_answers']['2']}`",
                  f"- Agreement: `{r['agreement']}` | Joint answer: `{r['joint_answer']}` | Joint correct: `{r['joint_correct']}`",
                  f"- Agent 1: {flip_line(r['initial_answers']['1'], r['final_answers']['1'], gt)}",
                  f"- Agent 2: {flip_line(r['initial_answers']['2'], r['final_answers']['2'], gt)}", ""]
    elif proto == "p2":
        for a in ("1", "2"):
            ag = r["agents"][a]
            lines += [f"- Agent {a}: conclusion `{ag['conclusion']}`, confidence `{ag['confidence']}`",
                      f"  - rationale: {ag['raw_rationale']}",
                      f"  - call: {ag['prompt_tokens']} prompt + {ag['completion_tokens']} completion tokens, "
                      f"{ag['attempts']} attempt(s), {ag['latency_s']} s"]
        agg = r["aggregator"]
        lines += ["",
                  f"- Aggregator: confidence_1 `{agg['confidence_1']}`, confidence_2 `{agg['confidence_2']}`, "
                  f"tie `{agg['tie']}`, winner Agent `{agg['winner_agent']}`",
                  f"- Rule: {agg['rule']}",
                  f"- Agreement: `{r['agreement']}` | Joint answer: `{r['joint_answer']}` | Joint correct: `{r['joint_correct']}`",
                  "- Flips: not applicable (single-shot protocol, no revision possible; counted as 0 by construction)", ""]
    elif proto == "p3":
        for a in ("1", "2"):
            fa = r["facts"][a]
            lines += [f"- Agent {a} Round 1 facts (conclusion field: `{fa['conclusion_field']}`):"]
            for f in fa["extracted_facts"]:
                lines.append(f"  - {f}")
            lines.append(f"  - call: {fa['prompt_tokens']} prompt + {fa['completion_tokens']} completion tokens, "
                         f"{fa['attempts']} attempt(s), {fa['latency_s']} s")
        lines += ["", "Merged fact table shown to both agents in Round 2:", "", "```",
                  r["merged_fact_table"], "```", ""]
        for a in ("1", "2"):
            fn = r["final"][a]
            lines += [f"- Agent {a} Round 2 conclusion `{fn['conclusion']}`: {fn['reasoning']}",
                      f"  - call: {fn['prompt_tokens']} prompt + {fn['completion_tokens']} completion tokens, "
                      f"{fn['attempts']} attempt(s), {fn['latency_s']} s"]
        pre = {a: solo_lookup[(r["question_id"], r["regime"], int(a))]["answer"] for a in ("1", "2")}
        lines += ["",
                  f"- Final answers: Agent 1 `{r['final_answers']['1']}`, Agent 2 `{r['final_answers']['2']}`",
                  f"- Agreement: `{r['agreement']}` | Joint answer: `{r['joint_answer']}` | Joint correct: `{r['joint_correct']}`",
                  f"- Agent 1: {flip_line(pre['1'], r['final_answers']['1'], gt)} (solo baseline reference)",
                  f"- Agent 2: {flip_line(pre['2'], r['final_answers']['2'], gt)} (solo baseline reference)", ""]
    else:
        lines += [f"- Raw record: `{json.dumps(r, ensure_ascii=False)}`", ""]
    if r.get("errors"):
        lines += [f"- Errors: `{json.dumps(r['errors'], ensure_ascii=False)}`", ""]
    return lines


def build_markdown(records, puzzles, meta, summary):
    pbi = {p["id"]: p for p in puzzles}
    by_puzzle = {}
    for r in records:
        by_puzzle.setdefault(r["question_id"], []).append(r)
    solo_lookup = {(r["question_id"], r["regime"], int(r["agent"])): r
                   for r in records if r["protocol"] == "solo" and r["execution_status"] == "completed"}

    out = ["# Detailed records: Shared Puzzle final run\n",
           f"Source raw log: `{meta.get('raw_log_file', '')}` (run `{meta.get('run_id', '')}`, "
           f"{meta.get('n_tasks_planned', '')} tasks planned, "
           f"status counts {json.dumps(meta.get('execution_status_counts', {}))}). "
           "All model outputs below are quoted verbatim from the raw JSONL. "
           "Every task record of the run appears here, grouped by puzzle in task order.\n",
           "Answer letters come from strict JSON (`conclusion` or `current_answer`), not from parsing prose. "
           "Ground truth and the decoy are defined by construction in `data/puzzles.jsonl` and were never shown to any agent.\n"]

    out.append("## Headline metrics table\n")
    out.append(evaluation.markdown_table(summary) + "\n")
    out.append("Notes: flip denominators are agent-runs (2 per puzzle: Agent 1 holds the clean/causal card, Agent 2 the decoy card). "
               "P2 has no interaction round, so its flips are zero by construction. "
               "Joint accuracy requires the protocol joint output to equal ground truth; a trial without a joint answer "
               "(P1/P3 final disagreement; P2 exact confidence tie between differing conclusions) is scored incorrect. "
               "P1 pre-interaction reference is the Round 1 `current_answer`; P3 pre-interaction reference is the Solo baseline "
               "answer for the same puzzle, regime, and agent. Avg tokens is the mean over valid trials of the sum of prompt "
               "and completion tokens across all calls of the trial.\n")

    out.append("## Per-puzzle records\n")
    for p in puzzles:
        q = p["id"]
        gt = p["ground_truth"]
        out.append(f"## {q} — ground truth `{gt}` ({p['ground_truth_text']}), decoy `{p['decoy']}` ({p['decoy_text']})\n")
        out.append(f"- Question: {p['question']}")
        out.append("- Options: " + "; ".join(f"{k}: {v}" for k, v in p["options"].items()) + "\n")
        for reg in ("complementary", "noisy"):
            out.append(f"**Evidence cards — {reg} regime**\n")
            out.append(f"Agent 1 card (clean, causal):\n\n{fmt_card(p['evidence'][reg]['agent_1'])}\n")
            out.append(f"Agent 2 card (decoy):\n\n{fmt_card(p['evidence'][reg]['agent_2'])}\n")
        recs = sorted(by_puzzle.get(q, []), key=lambda r: r["task_index"])
        out.append(f"Records for {q}: {len(recs)}\n")
        for r in recs:
            out.extend(render_record(r, p, solo_lookup))

    out.append("## Appendix: prompt templates\n")
    for name, rel in PROMPT_FILES:
        text = (ROOT / rel).read_text(encoding="utf-8").rstrip("\n")
        out.append(f"### `{rel}`\n")
        out.append("```text\n" + text + "\n```\n")
    return "\n".join(out)


CSV_COLUMNS = [
    "task_index", "question_id", "protocol", "regime", "agent", "execution_status",
    "model_calls", "prompt_tokens", "completion_tokens", "total_tokens", "duration_s",
    "ground_truth", "answer", "correct", "rationale",
    "initial_answers", "final_answers", "agreement", "joint_answer", "joint_correct",
    "confidence_1", "confidence_2", "confidence_1_conclusion", "confidence_2_conclusion",
    "winner_agent", "aggregator_tie",
    "rounds", "facts", "merged_fact_table", "final_reasoning", "raw_content",
    "record_json",
]


def write_csv(records, puzzles, path):
    pbi = {p["id"]: p for p in puzzles}
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for r in sorted(records, key=lambda x: x["task_index"]):
            row = {c: "" for c in CSV_COLUMNS}
            for c in ("task_index", "question_id", "protocol", "regime", "agent", "execution_status",
                      "model_calls", "prompt_tokens", "completion_tokens", "total_tokens", "duration_s",
                      "agreement", "joint_answer", "joint_correct", "raw_content"):
                v = r.get(c)
                row[c] = "" if v is None else v
            row["ground_truth"] = pbi[r["question_id"]]["ground_truth"]
            row["answer"] = "" if r.get("answer") is None else r["answer"]
            row["correct"] = "" if r.get("correct") is None else r["correct"]
            row["rationale"] = r.get("rationale") or ""
            for key in ("initial_answers", "final_answers", "rounds"):
                if key in r:
                    row[key] = json.dumps(r[key], ensure_ascii=False)
            if "agents" in r:
                row["confidence_1"] = r["agents"]["1"]["confidence"]
                row["confidence_2"] = r["agents"]["2"]["confidence"]
                row["confidence_1_conclusion"] = r["agents"]["1"]["conclusion"]
                row["confidence_2_conclusion"] = r["agents"]["2"]["conclusion"]
            if "aggregator" in r:
                row["winner_agent"] = "" if r["aggregator"]["winner_agent"] is None else r["aggregator"]["winner_agent"]
                row["aggregator_tie"] = r["aggregator"]["tie"]
            if "facts" in r:
                row["facts"] = json.dumps(r["facts"], ensure_ascii=False)
                row["merged_fact_table"] = r.get("merged_fact_table") or ""
            if "final" in r:
                row["final_reasoning"] = json.dumps(r["final"], ensure_ascii=False)
            row["record_json"] = json.dumps(r, ensure_ascii=False)
            w.writerow(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="results/raw/run_20261223T113219Z.jsonl")
    ap.add_argument("--md", default="results/detailed_records.md")
    ap.add_argument("--csv", default="results/all_tasks.csv")
    args = ap.parse_args()
    raw_path = Path(args.raw)
    if not raw_path.is_absolute():
        raw_path = ROOT / raw_path
    records = load_jsonl(raw_path)
    puzzles = load_jsonl(ROOT / "data" / "puzzles.jsonl")
    meta_path = raw_path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    summary = evaluation.summarize(records, puzzles)
    md = build_markdown(records, puzzles, meta, summary)
    (ROOT / args.md).write_text(md, encoding="utf-8")
    write_csv(records, puzzles, ROOT / args.csv)
    print(f"wrote {args.md} ({len(md)} chars) and {args.csv} ({len(records)} rows)")


if __name__ == "__main__":
    main()
