"""Experiment runner for the Shared Puzzle protocols.

Usage:
    python src/main.py --mode smoke                 # first 2 puzzles, all conditions, results/smoke/
    python src/main.py --mode full                  # all 30 puzzles, results/
    python src/main.py --mode full --resume results/raw/run_<id>.jsonl
"""
import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import agents  # noqa: E402
import evaluation  # noqa: E402
import experiment  # noqa: E402
from model_client import ModelClient, check_health  # noqa: E402

PROMPT_FILES = [
    "prompts/solo.txt", "prompts/oracle.txt", "prompts/p1_debate.txt",
    "prompts/p2_confidence.txt", "prompts/p3_facts.txt", "prompts/p3_synthesis.txt",
]


def load_env_file(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def load_puzzles():
    path = ROOT / "data" / "puzzles.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def skele_records(task, status, reason):
    return {
        "task_index": task["task_index"],
        "question_id": task["question_id"],
        "protocol": task["protocol"],
        "regime": task["regime"],
        "agent": task["agent"],
        "execution_status": status,
        "errors": [{"label": "runner", "error": {"type": "Skipped", "message": reason}}],
        "model_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        "calls": [], "duration_s": 0.0,
    }


def confirm_endpoint_down(base_url):
    for _ in range(2):
        if check_health(base_url, timeout=10.0):
            return False
        time.sleep(5)
    return True


def task_sig(task):
    return (task["question_id"], task["protocol"], task["regime"], task["agent"])


def run_plan(client, tasks, puzzles_by_id, max_workers, out_path, abort_event):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    records = []
    started = time.perf_counter()

    def work(task):
        if abort_event.is_set():
            rec = skele_records(task, "aborted_endpoint_unavailable", "endpoint health check failed earlier; task not executed")
            with lock:
                with open(out_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
            return rec
        rec = experiment.execute_task(client, puzzles_by_id[task["question_id"]], task)
        if rec["execution_status"] == "infrastructure_error" and not abort_event.is_set():
            if confirm_endpoint_down(client.base_url):
                abort_event.set()
        with lock:
            with open(out_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
        return rec

    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(work, t) for t in tasks]
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done += 1
            if done % 10 == 0 or done == len(tasks):
                completed = sum(1 for r in records if r["execution_status"] == "completed")
                elapsed = time.perf_counter() - started
                print(f"[{done}/{len(tasks)}] completed={completed} elapsed={elapsed:.0f}s abort={abort_event.is_set()}", flush=True)
    records.sort(key=lambda r: r["task_index"])
    return records


def write_meta(meta, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["smoke", "full"], required=True)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--resume", type=str, default=None,
                        help="Previous raw run JSONL: keep completed tasks and execute only the missing ones.")
    parser.add_argument("--limit", type=int, default=None, help="Debug: use only the first N puzzles.")
    args = parser.parse_args()

    load_env_file(ROOT / ".env")
    client = ModelClient()
    max_workers = args.workers or int(os.environ.get("LLM_MAX_WORKERS", "4"))

    puzzles_all = load_puzzles()
    if args.mode == "smoke":
        puzzles = puzzles_all[:2]
        results_dir = ROOT / "results" / "smoke"
        raw_dir = results_dir / "raw"
    else:
        puzzles = puzzles_all
        results_dir = ROOT / "results"
        raw_dir = results_dir / "raw"
    if args.limit:
        puzzles = puzzles[:args.limit]
    pbi = {p["id"]: p for p in puzzles}
    plan = experiment.build_tasks(puzzles)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = raw_dir / f"run_{run_id}.jsonl"
    if out_path.exists():
        raise SystemExit(f"Refusing to overwrite existing run file: {out_path}")

    kept = {}
    resumed_from = None
    if args.resume:
        src = Path(args.resume)
        if not src.is_absolute():
            src = ROOT / src
        prev = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
        plan_by_index = {t["task_index"]: t for t in plan}
        for r in prev:
            if r.get("execution_status") != "completed":
                continue
            t = plan_by_index.get(r["task_index"])
            if t is None or task_sig(r) != task_sig(t):
                raise SystemExit(f"Resume mismatch at task_index {r.get('task_index')}")
            if r["task_index"] in kept:
                raise SystemExit(f"Duplicate completed record at task_index {r['task_index']}")
            kept[r["task_index"]] = r
        resumed_from = str(src.relative_to(ROOT)).replace("\\", "/")
        plan = [t for t in plan if t["task_index"] not in kept]

    meta = {
        "run_id": run_id,
        "mode": args.mode,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "finished_at_utc": None,
        "raw_log_file": str(out_path.relative_to(ROOT)).replace("\\", "/"),
        "dataset": {
            "file": "data/puzzles.jsonl",
            "n_puzzles": len(puzzles),
            "builder": "scripts/build_puzzles.py",
            "puzzle_ids": [p["id"] for p in puzzles],
        },
        "model_config": client.config_dict(agents.MAX_TOKENS),
        "prompt_files": PROMPT_FILES,
        "protocols": experiment.PROTOCOLS,
        "regimes": experiment.REGIMES,
        "aggregator_p2": "higher confidence wins; exact confidence ties between differing conclusions yield no joint answer (scored incorrect)",
        "consensus_rule_p1_p3": "joint answer exists only when both agents' final answers agree; disagreement is recorded as no consensus and scored incorrect",
        "pre_interaction_reference": "P1: Round 1 current_answer; P3: Solo baseline answer (same puzzle/regime/agent); P2: no revision possible (flips zero by construction)",
        "evidence_assignment": "Agent 1 always holds the clean/causal card, Agent 2 always holds the decoy card; prompts never reveal this",
        "max_workers": max_workers,
        "n_tasks_planned": len(plan) + len(kept),
        "resumed_from": resumed_from,
        "resumed_completed_tasks_kept": len(kept),
        "tasks_executed_this_run": len(plan),
    }

    print(f"mode={args.mode} puzzles={len(puzzles)} tasks={len(plan)} (kept={len(kept)}) workers={max_workers} out={out_path}", flush=True)
    if not check_health(client.base_url):
        raise SystemExit("Endpoint /health check failed before the run started.")

    abort_event = threading.Event()
    t0 = time.time()
    records = run_plan(client, plan, pbi, max_workers, out_path, abort_event)
    elapsed = time.time() - t0
    if kept:
        records = sorted(list(kept.values()) + records, key=lambda r: r["task_index"])
        with open(out_path, "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    status_counts = {}
    for r in records:
        status_counts[r["execution_status"]] = status_counts.get(r["execution_status"], 0) + 1
    meta["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    meta["wall_time_s"] = round(elapsed, 1)
    meta["aborted_endpoint_unavailable"] = abort_event.is_set()
    meta["execution_status_counts"] = status_counts

    if abort_event.is_set():
        write_meta(meta, raw_dir / f"run_{run_id}.meta.json")
        print(f"ABORTED: endpoint stopped answering /health. counts={status_counts}", flush=True)
        sys.exit(2)

    if args.mode == "smoke":
        write_meta(meta, raw_dir / f"run_{run_id}.meta.json")
        summary = evaluation.summarize(records, puzzles)
        smoke = {
            "meta": meta,
            "execution_status_counts": summary["execution_status_counts"],
            "failed_or_skipped_tasks": summary["failed_or_skipped_tasks"],
            "cells": {k: {kk: vv for kk, vv in v.items() if kk != "per_question"} for k, v in summary["cells"].items()},
            "baselines": summary["baselines"],
            "markdown_table": evaluation.markdown_table(summary),
        }
        (results_dir / f"smoke_summary_{run_id}.json").write_text(json.dumps(smoke, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        print(evaluation.markdown_table(summary), flush=True)
        print(f"SMOKE DONE counts={status_counts} elapsed={elapsed:.0f}s", flush=True)
        return

    write_meta(meta, raw_dir / f"run_{run_id}.meta.json")
    summary, comparisons = evaluation.write_all(records, puzzles, meta, results_dir)
    print(evaluation.markdown_table(summary), flush=True)
    print("--- paired comparisons (selected) ---", flush=True)
    for c in comparisons:
        if c["mcnemar_exact_p"] is None:
            continue
        print(f"{c['comparison']}: {c['n_x_true']}/{c['n_pairs']} vs {c['n_y_true']}/{c['n_pairs']} "
              f"diff={c['diff']:+.3f} p={c['mcnemar_exact_p']:.4f}", flush=True)
    print(f"FULL RUN DONE counts={status_counts} elapsed={elapsed:.0f}s", flush=True)


if __name__ == "__main__":
    main()
