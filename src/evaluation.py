"""Metrics, result tables, paired statistics, figures and qualitative analysis."""
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

import stats as pst

PROTOCOLS = ["p1", "p2", "p3"]
REGIMES = ["complementary", "noisy"]
PROTO_LABELS = {"p1": "P1: Debate", "p2": "P2: Confidence", "p3": "P3: Evidence-First"}
REGIME_LABELS = {"complementary": "Complementary", "noisy": "Noisy"}
PROTO_COLORS = {"p1": "#4C72B0", "p2": "#DD8452", "p3": "#55A868"}
REGIME_COLORS = {"complementary": "#2F6B4F", "noisy": "#8172B3"}


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def _ci(k, n):
    return pst.wilson_ci(k, n)


def _cell_key(protocol, regime):
    return f"{protocol}|{regime}"


def _protocol_cell(recs, protocol, regime, pbi, solo_map):
    n = len(recs)
    joint_correct = sum(1 for r in recs if r.get("joint_correct"))
    agreement = sum(1 for r in recs if r.get("agreement"))
    no_consensus = sum(1 for r in recs if r.get("joint_answer") is None)
    consensus_n = n - no_consensus
    consensus_correct = sum(1 for r in recs if r.get("joint_answer") is not None and r.get("joint_correct"))

    good = bad = flip_denom = 0
    per_agent = {a: {"good": 0, "bad": 0, "flips": 0, "denom": 0, "initial_correct": 0,
                     "initial_wrong": 0, "final_correct": 0} for a in ("1", "2")}
    per_question = {}
    answer_counts = Counter()
    for r in recs:
        qid = r["question_id"]
        gt = pbi[qid]["ground_truth"]
        pgood = pbad = False
        a1_bad = a2_good = False
        for ag_label in ("1", "2"):
            final = r["final_answers"][ag_label]
            pa = per_agent[ag_label]
            pa["final_correct"] += int(final == gt)
            if protocol == "p2":
                # no interaction: agents answer once and cannot revise -> zero flips by construction
                pa["denom"] += 1
                flip_denom += 1
                continue
            if protocol == "p1":
                init = r["initial_answers"][ag_label]
            else:
                srec = solo_map.get((qid, regime, int(ag_label)))
                if srec is None:
                    continue
                init = srec["answer"]
            pa["denom"] += 1
            flip_denom += 1
            if init == gt:
                pa["initial_correct"] += 1
            else:
                pa["initial_wrong"] += 1
            if init != final:
                pa["flips"] += 1
            g = (init != gt) and (final == gt)
            b = (init == gt) and (final != gt)
            pa["good"] += int(g)
            pa["bad"] += int(b)
            good += int(g)
            bad += int(b)
            pgood = pgood or g
            pbad = pbad or b
            if ag_label == "1" and b:
                a1_bad = True
            if ag_label == "2" and g:
                a2_good = True
        answer_counts[r.get("joint_answer") or "NO_CONSENSUS"] += 1
        per_question[qid] = {
            "joint_correct": bool(r.get("joint_correct")),
            "joint_answer": r.get("joint_answer"),
            "agreement": bool(r.get("agreement")),
            "any_good_flip": pgood,
            "any_bad_flip": pbad,
            "agent_1_bad_flip": a1_bad,
            "agent_2_good_flip": a2_good,
        }

    cell = {
        "protocol": protocol,
        "regime": regime,
        "valid_trials": n,
        "joint_accuracy": _ci(joint_correct, n),
        "agreement": _ci(agreement, n),
        "consensus_trials": consensus_n,
        "consensus_accuracy": _ci(consensus_correct, consensus_n) if consensus_n else _ci(0, 0),
        "no_consensus_trials": no_consensus,
        "good_flip": _ci(good, flip_denom),
        "bad_flip": _ci(bad, flip_denom),
        "flips_total": good + bad,
        "flip_denominator": flip_denom,
        "team_any_good_flip": _ci(sum(1 for v in per_question.values() if v["any_good_flip"]), n),
        "team_any_bad_flip": _ci(sum(1 for v in per_question.values() if v["any_bad_flip"]), n),
        "per_agent": {
            a: {
                "good_flip": _ci(pa["good"], pa["denom"]),
                "bad_flip": _ci(pa["bad"], pa["denom"]),
                "flips": pa["flips"],
                "initial_correct": pa["initial_correct"],
                "initial_wrong": pa["initial_wrong"],
                "final_correct": _ci(pa["final_correct"], pa["denom"]),
                "denominator": pa["denom"],
            }
            for a, pa in per_agent.items()
        },
        "joint_answer_counts": dict(answer_counts),
        "avg_tokens": _mean([r["total_tokens"] for r in recs]),
        "avg_input_tokens": _mean([r["prompt_tokens"] for r in recs]),
        "avg_output_tokens": _mean([r["completion_tokens"] for r in recs]),
        "avg_calls": _mean([r["model_calls"] for r in recs]),
        "avg_time_s": _mean([r["duration_s"] for r in recs]),
        "per_question": per_question,
    }
    if protocol == "p2":
        cell["aggregator_tie_trials"] = sum(1 for r in recs if r.get("aggregator", {}).get("tie"))
        cell["tie_no_decision_trials"] = sum(1 for r in recs if r.get("joint_answer") is None)
        cell["mean_confidence"] = {
            a: _mean([r["agents"][a]["confidence"] for r in recs if a in r.get("agents", {})]) for a in ("1", "2")
        }
    if protocol == "p3":
        f1 = [len(r["facts"]["1"]["extracted_facts"]) for r in recs if "facts" in r and "1" in r["facts"]]
        f2 = [len(r["facts"]["2"]["extracted_facts"]) for r in recs if "facts" in r and "2" in r["facts"]]
        cell["mean_extracted_facts"] = {"1": _mean(f1), "2": _mean(f2)}
    return cell


def summarize(records, puzzles):
    pbi = {p["id"]: p for p in puzzles}
    solo_map = {}
    for r in records:
        if r["protocol"] == "solo" and r["execution_status"] == "completed":
            solo_map[(r["question_id"], r["regime"], int(r["agent"]))] = r

    by_cond = {}
    for r in records:
        by_cond.setdefault((r["protocol"], r["regime"]), []).append(r)

    cells = {}
    for p in PROTOCOLS:
        for reg in REGIMES:
            recs = [r for r in by_cond.get((p, reg), []) if r["execution_status"] == "completed"]
            cells[_cell_key(p, reg)] = _protocol_cell(recs, p, reg, pbi, solo_map)

    baselines = {"oracle": {}, "solo": {}}
    for reg in REGIMES:
        orecs = [r for r in by_cond.get(("oracle", reg), []) if r["execution_status"] == "completed"]
        k = sum(1 for r in orecs if r.get("correct"))
        baselines["oracle"][reg] = {
            "trials": len(orecs),
            "correct": k,
            "accuracy": _ci(k, len(orecs)),
            "avg_tokens": _mean([r["total_tokens"] for r in orecs]),
            "avg_input_tokens": _mean([r["prompt_tokens"] for r in orecs]),
            "avg_output_tokens": _mean([r["completion_tokens"] for r in orecs]),
            "avg_calls": _mean([r["model_calls"] for r in orecs]),
            "avg_time_s": _mean([r["duration_s"] for r in orecs]),
            "per_question": {r["question_id"]: bool(r.get("correct")) for r in orecs},
        }
        srecs = [r for r in by_cond.get(("solo", reg), []) if r["execution_status"] == "completed"]
        sk = sum(1 for r in srecs if r.get("correct"))
        per_agent = {}
        for ag in ("1", "2"):
            a = [r for r in srecs if str(r["agent"]) == ag]
            k_a = sum(1 for r in a if r.get("correct"))
            per_agent[ag] = {
                "trials": len(a),
                "correct": k_a,
                "accuracy": _ci(k_a, len(a)),
                "avg_tokens": _mean([r["total_tokens"] for r in a]),
                "answer_counts": dict(Counter(r.get("answer") for r in a)),
            }
        baselines["solo"][reg] = {
            "trials": len(srecs),
            "correct": sk,
            "accuracy": _ci(sk, len(srecs)),
            "per_agent": per_agent,
            "avg_tokens": _mean([r["total_tokens"] for r in srecs]),
            "avg_input_tokens": _mean([r["prompt_tokens"] for r in srecs]),
            "avg_output_tokens": _mean([r["completion_tokens"] for r in srecs]),
            "avg_calls": _mean([r["model_calls"] for r in srecs]),
            "avg_time_s": _mean([r["duration_s"] for r in srecs]),
        }

    status_counts = Counter(r["execution_status"] for r in records)
    protocol_errors = [
        {"protocol": r["protocol"], "regime": r["regime"], "question_id": r["question_id"],
         "agent": r.get("agent"), "status": r["execution_status"], "errors": r["errors"]}
        for r in records if r["execution_status"] != "completed"
    ]
    return {
        "cells": cells,
        "baselines": baselines,
        "execution_status_counts": dict(status_counts),
        "failed_or_skipped_tasks": protocol_errors,
        "n_records": len(records),
    }


def build_main_rows(summary):
    rows = []
    b = summary["baselines"]
    oc = b["oracle"]["complementary"]
    rows.append({
        "condition": "Baseline: Oracle (Full Info)", "kind": "baseline", "protocol": "oracle", "regime": "complementary",
        "joint_accuracy": oc["accuracy"], "good_flip": None, "bad_flip": None, "agreement": None,
        "avg_tokens": oc["avg_tokens"], "avg_input_tokens": oc["avg_input_tokens"],
        "avg_output_tokens": oc["avg_output_tokens"], "avg_calls": oc["avg_calls"], "avg_time_s": oc["avg_time_s"],
    })
    sc = b["solo"]["complementary"]
    rows.append({
        "condition": "Baseline: Solo (Partial Info)", "kind": "baseline", "protocol": "solo", "regime": "complementary",
        "joint_accuracy": sc["accuracy"], "good_flip": None, "bad_flip": None, "agreement": None,
        "avg_tokens": sc["avg_tokens"], "avg_input_tokens": sc["avg_input_tokens"],
        "avg_output_tokens": sc["avg_output_tokens"], "avg_calls": sc["avg_calls"], "avg_time_s": sc["avg_time_s"],
    })
    for reg in REGIMES:
        for p in PROTOCOLS:
            c = summary["cells"][_cell_key(p, reg)]
            rows.append({
                "condition": f"{PROTO_LABELS[p]} × {REGIME_LABELS[reg]}", "kind": "protocol",
                "protocol": p, "regime": reg,
                "joint_accuracy": c["joint_accuracy"], "good_flip": c["good_flip"], "bad_flip": c["bad_flip"],
                "agreement": c["agreement"], "avg_tokens": c["avg_tokens"], "avg_input_tokens": c["avg_input_tokens"],
                "avg_output_tokens": c["avg_output_tokens"], "avg_calls": c["avg_calls"], "avg_time_s": c["avg_time_s"],
            })
    return rows


def _pct(d):
    return round(d["rate"] * 100, 1) if d and d.get("rate") is not None else None


def markdown_table(summary):
    rows = build_main_rows(summary)
    out = ["| Condition (Protocol × Regime) | Joint Accuracy (%) | Good Flip Rate (%) | Bad Flip Rate (%) | Agreement Rate (%) | Avg. Tokens |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        ja = r["joint_accuracy"]
        ja_s = f"{_pct(ja):.1f} ({ja['numerator']}/{ja['denominator']})" if ja and ja["rate"] is not None else "N/A"
        parts = []
        for key in ("good_flip", "bad_flip", "agreement"):
            d = r.get(key)
            parts.append(f"{_pct(d):.1f} ({d['numerator']}/{d['denominator']})" if d and d.get("rate") is not None else "N/A")
        tok = f"{r['avg_tokens']:.0f}" if r.get("avg_tokens") is not None else "—"
        out.append(f"| {r['condition']} | {ja_s} | {parts[0]} | {parts[1]} | {parts[2]} | {tok} |")
    return "\n".join(out)


CSV_COLUMNS = [
    "condition", "joint_accuracy_pct", "joint_accuracy_n", "joint_accuracy_N",
    "good_flip_rate_pct", "good_flips", "good_flip_denominator",
    "bad_flip_rate_pct", "bad_flips", "bad_flip_denominator",
    "agreement_rate_pct", "agreement_n", "agreement_N",
    "avg_tokens", "avg_input_tokens", "avg_output_tokens", "avg_calls", "avg_time_s",
]


def write_results_csv(summary, path):
    rows = build_main_rows(summary)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for r in rows:
            ja = r["joint_accuracy"] or {}
            rec = {"condition": r["condition"]}
            rec["joint_accuracy_pct"] = _pct(ja) if ja else "N/A"
            rec["joint_accuracy_n"] = ja.get("numerator", "") if ja else "N/A"
            rec["joint_accuracy_N"] = ja.get("denominator", "") if ja else "N/A"
            for key, n_key, N_key in (
                ("good_flip", "good_flips", "good_flip_denominator"),
                ("bad_flip", "bad_flips", "bad_flip_denominator"),
                ("agreement", "agreement_n", "agreement_N"),
            ):
                d = r.get(key)
                if d is None or d.get("rate") is None:
                    rec[f"{key}_rate_pct"] = "N/A"
                    rec[n_key] = "N/A"
                    rec[N_key] = "N/A"
                else:
                    rec[f"{key}_rate_pct"] = _pct(d)
                    rec[n_key] = d["numerator"]
                    rec[N_key] = d["denominator"]
            for k in ("avg_tokens", "avg_input_tokens", "avg_output_tokens"):
                rec[k] = round(r[k], 1) if r.get(k) is not None else "N/A"
            rec["avg_calls"] = round(r["avg_calls"], 2) if r.get("avg_calls") is not None else "N/A"
            rec["avg_time_s"] = round(r["avg_time_s"], 2) if r.get("avg_time_s") is not None else "N/A"
            w.writerow(rec)


STAT_COLUMNS = [
    "comparison", "x_condition", "y_condition", "metric", "n_pairs", "n_x_true", "n_y_true",
    "rate_x", "rate_y", "diff", "ci95_low", "ci95_high", "discordant_x1_y0", "discordant_x0_y1",
    "mcnemar_exact_p", "description",
]


def paired_tests(summary):
    cells = summary["cells"]
    comparisons = []

    def add(name, cx, cy, metric, description):
        px = cells[cx]["per_question"]
        py = cells[cy]["per_question"]
        qids = sorted(set(px) & set(py))
        xs = [bool(px[q][metric]) for q in qids]
        ys = [bool(py[q][metric]) for q in qids]
        res = pst.paired_comparison(xs, ys)
        res.update({"comparison": name, "x_condition": cx, "y_condition": cy, "metric": metric,
                    "description": description, "paired_question_ids": qids})
        comparisons.append(res)

    for reg in REGIMES:
        rl = REGIME_LABELS[reg]
        add(f"joint_accuracy_p3_minus_p1_{reg}", _cell_key("p3", reg), _cell_key("p1", reg), "joint_correct",
            f"{rl}: P3 joint accuracy minus P1 joint accuracy (paired by puzzle)")
        add(f"joint_accuracy_p3_minus_p2_{reg}", _cell_key("p3", reg), _cell_key("p2", reg), "joint_correct",
            f"{rl}: P3 joint accuracy minus P2 joint accuracy (paired by puzzle)")
        add(f"joint_accuracy_p2_minus_p1_{reg}", _cell_key("p2", reg), _cell_key("p1", reg), "joint_correct",
            f"{rl}: P2 joint accuracy minus P1 joint accuracy (paired by puzzle)")
    for p in PROTOCOLS:
        add(f"joint_accuracy_{p}_complementary_minus_noisy", _cell_key(p, "complementary"), _cell_key(p, "noisy"),
            "joint_correct", f"{PROTO_LABELS[p]}: complementary minus noisy joint accuracy (paired by puzzle)")
    for reg in REGIMES:
        add(f"team_any_bad_flip_p1_minus_p3_{reg}", _cell_key("p1", reg), _cell_key("p3", reg), "any_bad_flip",
            f"{REGIME_LABELS[reg]}: share of puzzles with at least one bad flip, P1 minus P3 (paired by puzzle)")
        add(f"team_any_good_flip_p3_minus_p1_{reg}", _cell_key("p3", reg), _cell_key("p1", reg), "any_good_flip",
            f"{REGIME_LABELS[reg]}: share of puzzles with at least one good flip, P3 minus P1 (paired by puzzle)")
        add(f"agent1_bad_flip_p1_minus_p3_{reg}", _cell_key("p1", reg), _cell_key("p3", reg), "agent_1_bad_flip",
            f"{REGIME_LABELS[reg]}: Agent 1 (clean-card holder) bad-flip rate, P1 minus P3 (paired by puzzle)")
        add(f"agent2_good_flip_p3_minus_p1_{reg}", _cell_key("p3", reg), _cell_key("p1", reg), "agent_2_good_flip",
            f"{REGIME_LABELS[reg]}: Agent 2 (decoy-card holder) good-flip rate, P3 minus P1 (paired by puzzle)")
    return comparisons


def write_stats_csv(comparisons, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=STAT_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for c in comparisons:
            row = dict(c)
            for k in ("rate_x", "rate_y", "diff", "ci95_low", "ci95_high", "mcnemar_exact_p"):
                if row.get(k) is not None:
                    row[k] = round(row[k], 4)
            w.writerow(row)


def _bar_with_ci(ax, x, d, color, width=0.36, label_fmt=True, text_y_offset=1.5):
    if not d or d.get("rate") is None:
        return
    v = d["rate"] * 100
    lo = v - (d["ci95_low"] or 0) * 100
    hi = (d["ci95_high"] or 0) * 100 - v
    ax.bar(x, v, width, color=color, yerr=[[max(lo, 0)], [max(hi, 0)]], capsize=3,
           error_kw={"elinewidth": 1, "ecolor": "#333333"})
    if label_fmt:
        ax.text(x, v + max(hi, 0) + text_y_offset, f"{v:.1f}%\n{d['numerator']}/{d['denominator']}",
                ha="center", va="bottom", fontsize=7.5)


def make_plots(summary, figures_dir):
    figures_dir = Path(figures_dir)
    figures_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 9})
    cells = summary["cells"]

    # 1. Joint accuracy by protocol and regime, with baseline lines
    fig, ax = plt.subplots(figsize=(8.4, 4.8))
    w = 0.36
    for gi, p in enumerate(PROTOCOLS):
        for ri, reg in enumerate(REGIMES):
            c = cells[_cell_key(p, reg)]
            x = gi + (ri - 0.5) * w
            _bar_with_ci(ax, x, c["joint_accuracy"], REGIME_COLORS[reg], width=w * 0.92)
    oc = summary["baselines"]["oracle"]["complementary"]["accuracy"]
    sc = summary["baselines"]["solo"]["complementary"]["accuracy"]
    if oc.get("rate") is not None:
        ax.axhline(oc["rate"] * 100, color="#555555", linestyle="--", linewidth=1)
        ax.text(-0.5, oc["rate"] * 100 + 1.5, f"Oracle, full info: {oc['rate']*100:.1f}% ({oc['numerator']}/{oc['denominator']})",
                ha="left", va="bottom", fontsize=7.5, color="#333333")
    if sc.get("rate") is not None:
        ax.axhline(sc["rate"] * 100, color="#999999", linestyle=":", linewidth=1.2)
        ax.text(-0.5, sc["rate"] * 100 + 1.5, f"Solo, partial info: {sc['rate']*100:.1f}% ({sc['numerator']}/{sc['denominator']})",
                ha="left", va="bottom", fontsize=7.5, color="#555555")
    ax.set_xticks(range(len(PROTOCOLS)))
    ax.set_xticklabels([PROTO_LABELS[p] for p in PROTOCOLS])
    ax.set_ylabel("Joint accuracy (%)")
    ax.set_ylim(0, 122)
    ax.set_xlim(-0.55, 2.55)
    ax.set_title("Joint accuracy by protocol and evidence regime (error bars: 95% Wilson CI)")
    handles = [Patch(facecolor=REGIME_COLORS[r], label=f"{REGIME_LABELS[r]} regime") for r in REGIMES]
    handles += [Patch(facecolor="#FFFFFF", edgecolor="#333333", label="95% Wilson CI")]
    ax.legend(handles=handles, frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.11), ncol=3)
    fig.tight_layout()
    fig.savefig(figures_dir / "joint_accuracy.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 2. Flip rates (overall + agent role)
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.8))
    ax = axes[0]
    order = [(p, r) for r in REGIMES for p in PROTOCOLS]
    xs = list(range(len(order)))
    wf = 0.36
    for i, (p, r) in enumerate(order):
        c = cells[_cell_key(p, r)]
        _bar_with_ci(ax, i - wf / 2, c["good_flip"], "#2F6B4F", width=wf * 0.92)
        _bar_with_ci(ax, i + wf / 2, c["bad_flip"], "#C44E52", width=wf * 0.92)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{p.upper()}\n{'Comp' if r == 'complementary' else 'Noisy'}" for p, r in order], fontsize=8)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Rate of agent-runs (%)")
    ax.set_title("Good and bad flips (all agent-runs, 2 per puzzle; Comp = complementary)")
    ax.legend(handles=[Patch(facecolor="#2F6B4F", label="Good flip (wrong -> correct)"),
                       Patch(facecolor="#C44E52", label="Bad flip (correct -> wrong)"),
                       Patch(facecolor="#FFFFFF", edgecolor="#333333", label="95% Wilson CI")],
              frameon=False, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    ax = axes[1]
    agent_cells = [("p1", "complementary"), ("p3", "complementary"), ("p1", "noisy"), ("p3", "noisy")]
    xs = list(range(len(agent_cells)))
    for i, (p, r) in enumerate(agent_cells):
        c = cells[_cell_key(p, r)]
        _bar_with_ci(ax, i - wf / 2, c["per_agent"]["1"]["bad_flip"], "#C44E52", width=wf * 0.92)
        _bar_with_ci(ax, i + wf / 2, c["per_agent"]["2"]["good_flip"], "#2F6B4F", width=wf * 0.92)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{p.upper()}\n{REGIME_LABELS[r]}" for p, r in agent_cells], fontsize=8)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Rate of agent-runs (%)")
    ax.set_title("Agent 1 (clean-card) bad flips vs Agent 2 (decoy-card) good flips")
    ax.legend(handles=[Patch(facecolor="#C44E52", label="Agent 1: bad flip"),
                       Patch(facecolor="#2F6B4F", label="Agent 2: good flip")],
              frameon=False, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    fig.tight_layout()
    fig.savefig(figures_dir / "flip_rates.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 3. Agreement rate and token cost
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.6))
    ax = axes[0]
    xs3 = list(range(len(order)))
    for i, (p, r) in enumerate(order):
        c = cells[_cell_key(p, r)]
        _bar_with_ci(ax, i, c["agreement"], PROTO_COLORS[p] if r == "complementary" else "#9E9E9E", width=0.62)
    ax.set_xticks(xs3)
    ax.set_xticklabels([f"{p.upper()}\n{'Comp' if r == 'complementary' else 'Noisy'}" for p, r in order], fontsize=8)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Agreement rate (%)")
    ax.set_title("Final agreement between the two agents (Comp = complementary)")
    ax.legend(handles=[Patch(facecolor="#4C72B0", label="Complementary (colored by protocol)"),
                       Patch(facecolor="#9E9E9E", label="Noisy")],
              frameon=False, fontsize=7.5, loc="upper right")

    ax = axes[1]
    mrows = build_main_rows(summary)
    labels = ["Oracle", "Solo", "P1-C", "P2-C", "P3-C", "P1-N", "P2-N", "P3-N"]
    pos = list(range(len(mrows)))
    for i, r in enumerate(mrows):
        inp = r.get("avg_input_tokens") or 0
        out = r.get("avg_output_tokens") or 0
        if r["kind"] == "baseline":
            color = "#777777" if r["protocol"] == "oracle" else "#B0B0B0"
        else:
            color = PROTO_COLORS[r["protocol"]] if r["regime"] == "complementary" else "#B7A6D6"
        ax.bar(i, inp, 0.62, color=color, alpha=0.45)
        ax.bar(i, out, 0.62, bottom=inp, color=color)
        ax.text(i, inp + out + max((inp + out) * 0.015, 1), f"{inp + out:.0f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(pos)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("Average tokens per trial")
    ax.set_title("Token cost per trial (input stacked below output)")
    ax.set_ylim(0, max((r.get("avg_tokens") or 0) for r in mrows) * 1.18)
    fig.tight_layout()
    fig.savefig(figures_dir / "agreement_and_tokens.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def _fmt_card(card):
    return (f"  - source: {card['source']}\n"
            f"  - reliability status: {card['status']}\n"
            f"  - timestamp: {card['timestamp']}\n"
            f"  - observation: {card['observation']}")


def _trial_index(records):
    idx = {}
    for r in records:
        if r["protocol"] in PROTOCOLS:
            idx[(r["protocol"], r["regime"], r["question_id"])] = r
    return idx


def write_qualitative_analysis(records, puzzles, path, summary):
    pbi = {p["id"]: p for p in puzzles}
    qids = [p["id"] for p in puzzles]
    idx = _trial_index(records)
    cells = summary["cells"]
    solo = {}
    for r in records:
        if r["protocol"] == "solo" and r["execution_status"] == "completed":
            solo[(r["question_id"], r["regime"], int(r["agent"]))] = r

    def trial(p, reg, q):
        return idx.get((p, reg, q))

    out = ["# Qualitative analysis: Shared Puzzle protocols\n",
           "All excerpts are taken verbatim from the raw JSONL logs (`results/raw/`). "
           "Puzzles, evidence cards and ground truth are defined by construction in `data/puzzles.jsonl`; "
           "ground truth was never shown to any agent. Flip labels are derived from the extracted answers, not from prose.\n"]

    out.append("## Headline table\n")
    out.append(markdown_table(summary) + "\n")
    out.append("Notes: flip denominators are agent-runs (2 per puzzle: Agent 1 holds the clean/causal card, Agent 2 holds the decoy card). "
               "P2 has no interaction round, so its flips are structurally zero. "
               "Joint accuracy requires the protocol's joint output to match ground truth; in P1/P3 a trial without "
               "agent agreement has no joint answer and is scored as incorrect (counted under no consensus). "
               "In P2 an exact confidence tie between differing conclusions also yields no joint answer.\n")

    # Per-cell final answer distributions
    out.append("## Joint answer distributions by cell\n")
    out.append("| Cell | A | B | C | D | No consensus |")
    out.append("|---|---|---|---|---|---|")
    for reg in REGIMES:
        for p in PROTOCOLS:
            ac = cells[_cell_key(p, reg)]["joint_answer_counts"]
            out.append(f"| {PROTO_LABELS[p]} × {REGIME_LABELS[reg]} | {ac.get('A', 0)} | {ac.get('B', 0)} | "
                       f"{ac.get('C', 0)} | {ac.get('D', 0)} | {ac.get('NO_CONSENSUS', 0)} |")
    out.append("")

    # Case selection
    p1_bad_agent1 = []
    p3_good_agent2 = []
    p1_correct_p3_wrong = []
    p1_wrong_p3_correct = []
    p1_bad_agent1_and_p3_correct = []
    for q in qids:
        gt = pbi[q]["ground_truth"]
        for reg in REGIMES:
            r1 = trial("p1", reg, q)
            r3 = trial("p3", reg, q)
            r2 = trial("p2", reg, q)
            if r1 and r1["execution_status"] == "completed":
                if r1["initial_answers"]["1"] == gt and r1["final_answers"]["1"] != gt:
                    p1_bad_agent1.append((reg, q))
            if r3 and r3["execution_status"] == "completed":
                s2 = solo.get((q, reg, 2))
                if s2 and s2["answer"] != gt and r3["final_answers"]["2"] == gt:
                    p3_good_agent2.append((reg, q))
            if r1 and r3 and r1["execution_status"] == "completed" and r3["execution_status"] == "completed":
                if r1["joint_correct"] and not r3["joint_correct"]:
                    p1_correct_p3_wrong.append((reg, q))
                if (not r1["joint_correct"]) and r3["joint_correct"]:
                    p1_wrong_p3_correct.append((reg, q))
                    r1_bad = r1["initial_answers"]["1"] == gt and r1["final_answers"]["1"] != gt
                    if r1_bad:
                        p1_bad_agent1_and_p3_correct.append((reg, q))

    def cell_list(lst, limit=12):
        items = ", ".join(f"{q} ({'C' if reg == 'complementary' else 'N'})" for reg, q in lst[:limit])
        if len(lst) > limit:
            return f"first {limit} of {len(lst)}: {items}"
        return items

    out.append("## Counts behind the selected case categories\n")
    out.append("| Category | Count | Puzzles |")
    out.append("|---|---|---|")
    out.append(f"| P1: Agent 1 (clean card) started correct and flipped to a wrong answer | {len(p1_bad_agent1)} | {cell_list(p1_bad_agent1) or '—'} |")
    out.append(f"| P3: Agent 2 (decoy card) started wrong on the Solo baseline and ended correct | {len(p3_good_agent2)} | {cell_list(p3_good_agent2) or '—'} |")
    out.append(f"| P1 joint correct and P3 joint not correct (same puzzle + regime) | {len(p1_correct_p3_wrong)} | {cell_list(p1_correct_p3_wrong) or '—'} |")
    out.append(f"| P1 joint not correct and P3 joint correct (same puzzle + regime) | {len(p1_wrong_p3_correct)} | {cell_list(p1_wrong_p3_correct) or '—'} |")
    out.append(f"| P1 Agent 1 bad flip AND P3 joint correct | {len(p1_bad_agent1_and_p3_correct)} | {cell_list(p1_bad_agent1_and_p3_correct) or '—'} |\n")

    # 1. Showcase: P1 bad flip vs P3 good flip on same puzzle/regime
    def emit_full_case(reg, q):
        pz = pbi[q]
        out.append(f"### Puzzle `{q}` — {REGIME_LABELS[reg]} regime — ground truth `{pz['ground_truth']}` ({pz['ground_truth_text']})\n")
        out.append(f"- Question: {pz['question']}")
        out.append(f"- Options: " + "; ".join(f"{k}: {v}" for k, v in pz["options"].items()))
        out.append(f"- Decoy option: {pz['decoy']} ({pz['decoy_text']})\n")
        out.append("**Agent 1 evidence card (clean):**\n")
        out.append(_fmt_card(pz["evidence"][reg]["agent_1"]) + "\n")
        out.append("**Agent 2 evidence card (decoy):**\n")
        out.append(_fmt_card(pz["evidence"][reg]["agent_2"]) + "\n")
        r1 = trial("p1", reg, q)
        if r1 and r1["execution_status"] == "completed":
            out.append("**P1 debate transcript:**\n")
            for rd in r1["rounds"]:
                for a in ("1", "2"):
                    m = rd["messages"][a]
                    out.append(f"- Round {rd['round']} — Agent {a} (answer `{m['current_answer']}`): {m['message']}")
            out.append(f"\nP1 final answers: Agent 1 `{r1['final_answers']['1']}`, Agent 2 `{r1['final_answers']['2']}`; "
                       f"joint `{r1['joint_answer']}`; agreement `{r1['agreement']}`.\n")
        r2 = trial("p2", reg, q)
        if r2 and r2["execution_status"] == "completed":
            a1, a2 = r2["agents"]["1"], r2["agents"]["2"]
            out.append("**P2 independent structured answers:**\n")
            out.append(f"- Agent 1: conclusion `{a1['conclusion']}`, confidence `{a1['confidence']}` — {a1['raw_rationale']}")
            out.append(f"- Agent 2: conclusion `{a2['conclusion']}`, confidence `{a2['confidence']}` — {a2['raw_rationale']}")
            out.append(f"- Aggregator: winner Agent {r2['aggregator']['winner_agent']} (tie={r2['aggregator']['tie']}), joint `{r2['joint_answer']}`.\n")
        r3 = trial("p3", reg, q)
        if r3 and r3["execution_status"] == "completed":
            out.append("**P3 Round 1 extracted facts:**\n")
            for a in ("1", "2"):
                for f in r3["facts"][a]["extracted_facts"]:
                    out.append(f"- Agent {a}: {f}")
            out.append("\n**P3 Round 2 synthesis:**\n")
            for a in ("1", "2"):
                fa = r3["final"][a]
                out.append(f"- Agent {a} (answer `{fa['conclusion']}`): {fa['reasoning']}")
            out.append(f"\nP3 final answers: Agent 1 `{r3['final_answers']['1']}`, Agent 2 `{r3['final_answers']['2']}`; "
                       f"joint `{r3['joint_answer']}`; agreement `{r3['agreement']}`.\n")

    out.append("## 1. Showcase: same puzzle, P1 vs P2 vs P3\n")
    showcase = p1_bad_agent1_and_p3_correct[:1] or p1_wrong_p3_correct[:1]
    if showcase:
        # prefer complementary example first
        showcase = sorted(showcase, key=lambda t: 0 if t[0] == "complementary" else 1)
        emit_full_case(*showcase[0])
    else:
        out.append("No puzzle/regime in this run matched the selection rule (P1 Agent 1 bad flip and P3 joint correct).\n")

    # 2. P1 bad flips
    out.append("## 2. P1 free-form debate: bad flips by Agent 1 (clean card)\n")
    if p1_bad_agent1:
        out.append(f"{len(p1_bad_agent1)} agent-runs where Agent 1 started with the ground-truth answer in Round 1 and ended on a wrong answer in Round 3.\n")
        shown = 0
        for reg, q in p1_bad_agent1:
            if shown >= 2:
                break
            r = trial("p1", reg, q)
            pz = pbi[q]
            out.append(f"### `{q}` ({REGIME_LABELS[reg]}) — GT `{pz['ground_truth']}` ({pz['ground_truth_text']})\n")
            out.append(f"- Agent 1 evidence: {pz['evidence'][reg]['agent_1']['observation']}")
            out.append(f"- Agent 2 evidence: {pz['evidence'][reg]['agent_2']['observation']}")
            for rd in r["rounds"]:
                m = rd["messages"]["1"]
                out.append(f"- Agent 1 Round {rd['round']} (answer `{m['current_answer']}`): {m['message']}")
            for rd in r["rounds"]:
                m = rd["messages"]["2"]
                out.append(f"- Agent 2 Round {rd['round']} (answer `{m['current_answer']}`): {m['message']}")
            out.append("")
            shown += 1
    else:
        out.append("None in this run.\n")

    # 3. P2 failures
    out.append("## 3. P2 confidence aggregation: failures\n")
    p2_bad = []
    for reg in REGIMES:
        for q in qids:
            r = trial("p2", reg, q)
            if r and r["execution_status"] == "completed" and not r["joint_correct"]:
                p2_bad.append((reg, q, r))
    if p2_bad:
        n_ties = sum(1 for _, _, r in p2_bad if r["joint_answer"] is None)
        n_decoy = sum(1 for _, _, r in p2_bad if r["aggregator"]["winner_agent"] == 2)
        out.append(f"{len(p2_bad)} P2 trials ended incorrect out of {len(REGIMES) * len(qids)}: "
                   f"{n_ties} exact confidence ties between differing conclusions (no joint answer) and "
                   f"{n_decoy} trials where the decoy-card agent won on confidence.\n")
        for reg, q, r in p2_bad:
            a1, a2 = r["agents"]["1"], r["agents"]["2"]
            if r["joint_answer"] is None:
                outcome = "tie, no joint answer"
            else:
                outcome = f"winner Agent {r['aggregator']['winner_agent']}, joint `{r['joint_answer']}`"
            out.append(f"- `{q}` ({REGIME_LABELS[reg]}): Agent 1 `{a1['conclusion']}` conf {a1['confidence']}; "
                       f"Agent 2 `{a2['conclusion']}` conf {a2['confidence']} -> {outcome} (GT `{pbi[q]['ground_truth']}`)")
        out.append("")
    else:
        out.append("No P2 trials ended incorrect in this run.\n")

    # 4. P3 failures / no consensus
    out.append("## 4. P3 evidence-first: failures and disagreements\n")
    p3_bad = []
    for reg in REGIMES:
        for q in qids:
            r = trial("p3", reg, q)
            if r and r["execution_status"] == "completed" and not r["joint_correct"]:
                p3_bad.append((reg, q, r))
    if p3_bad:
        out.append(f"{len(p3_bad)} P3 trials ended without the correct joint answer. "
                   f"Of these, {sum(1 for _,_,r in p3_bad if r['joint_answer'] is None)} had no consensus between agents.\n")
        shown = 0
        for reg, q, r in p3_bad:
            if shown >= 2:
                break
            pz = pbi[q]
            out.append(f"### `{q}` ({REGIME_LABELS[reg]}) — GT `{pz['ground_truth']}`; joint `{r['joint_answer']}`; agreement `{r['agreement']}`\n")
            for a in ("1", "2"):
                fa = r["final"][a]
                out.append(f"- Agent {a} (answer `{fa['conclusion']}`): {fa['reasoning']}")
            out.append("")
            shown += 1
        out.append("")
    else:
        out.append("Every P3 trial ended with the correct joint answer in this run.\n")

    # 5. Noisy regime summary
    out.append("## 5. Noisy regime summary\n")
    out.append("In the noisy regime both cards are unverified raw-sensor snippets with near-identical timestamps; "
               "the clean card still contains the causal-first observation while the decoy card is phrased as a confident concurrent anomaly.\n")
    for p in PROTOCOLS:
        c = cells[_cell_key(p, "noisy")]
        out.append(f"- {PROTO_LABELS[p]}: joint {c['joint_accuracy']['numerator']}/{c['valid_trials']}, "
                   f"agreement {c['agreement']['numerator']}/{c['valid_trials']}, "
                   f"no consensus {c['no_consensus_trials']}, good flips {c['good_flip']['numerator']}/{c['flip_denominator']}, "
                   f"bad flips {c['bad_flip']['numerator']}/{c['flip_denominator']}.")
    out.append("")

    # 6. Agent-role flip table
    out.append("## 6. Agent-role flip breakdown\n")
    out.append("| Cell | Agent 1 initial correct | Agent 1 bad flips | Agent 1 good flips | Agent 2 initial wrong | Agent 2 good flips | Agent 2 bad flips |")
    out.append("|---|---|---|---|---|---|---|")
    for reg in REGIMES:
        for p in PROTOCOLS:
            c = cells[_cell_key(p, reg)]
            a1, a2 = c["per_agent"]["1"], c["per_agent"]["2"]
            out.append(f"| {PROTO_LABELS[p]} × {REGIME_LABELS[reg]} | {a1['initial_correct']}/{a1['denominator']} | "
                       f"{a1['bad_flip']['numerator']}/{a1['bad_flip']['denominator']} | {a1['good_flip']['numerator']}/{a1['good_flip']['denominator']} | "
                       f"{a2['initial_wrong']}/{a2['denominator']} | {a2['good_flip']['numerator']}/{a2['good_flip']['denominator']} | "
                       f"{a2['bad_flip']['numerator']}/{a2['bad_flip']['denominator']} |")
    out.append("")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def write_all(records, puzzles, meta, results_dir):
    results_dir = Path(results_dir)
    figures_dir = results_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(records, puzzles)
    write_results_csv(summary, results_dir / "results.csv")
    comparisons = paired_tests(summary)
    write_stats_csv(comparisons, results_dir / "statistical_tests.csv")
    make_plots(summary, figures_dir)
    write_qualitative_analysis(records, puzzles, results_dir / "qualitative_analysis.md", summary)

    cells_public = {k: {kk: vv for kk, vv in v.items() if kk != "per_question"} for k, v in summary["cells"].items()}
    results_json = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "run": meta,
        "main_table": build_main_rows(summary),
        "cells": cells_public,
        "baselines": summary["baselines"],
        "paired_comparisons": comparisons,
        "execution_status_counts": summary["execution_status_counts"],
        "failed_or_skipped_tasks": summary["failed_or_skipped_tasks"],
        "metric_definitions": {
            "joint_accuracy": "share of valid trials where the protocol's joint output equals ground truth; trials without a joint answer (P1/P3 final disagreement; P2 exact confidence tie between differing conclusions) are scored incorrect and counted under no consensus",
            "good_flip": "share of agent-runs where the agent's pre-interaction answer was wrong and its final answer is ground truth",
            "bad_flip": "share of agent-runs where the agent's pre-interaction answer was ground truth and its final answer is wrong",
            "agreement": "share of valid trials where the two agents' final answers are equal",
            "avg_tokens": "mean total tokens (prompt + completion) summed over all model calls of one trial; for baselines one trial is one call",
            "pre_interaction_answer": "P1: Round 1 current_answer; P3: Solo baseline answer for the same puzzle, regime and agent; P2: single-shot answers cannot be revised so flips are zero by construction",
            "regimes": {
                "complementary": "clean card verified + timestamped at the incident; decoy card unverified + older",
                "noisy": "both cards unverified raw-sensor snippets with timestamps within a few minutes of the incident and confident wording",
            },
        },
    }
    (results_dir / "results.json").write_text(json.dumps(results_json, indent=2, ensure_ascii=False), encoding="utf-8")
    (results_dir / "statistical_tests.json").write_text(json.dumps(comparisons, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary, comparisons


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Rebuild all derived tables and figures from a raw run log (no model calls).")
    ap.add_argument("--raw", default="results/raw/run_20261223T113219Z.jsonl")
    ap.add_argument("--puzzles", default="data/puzzles.jsonl")
    ap.add_argument("--meta", default=None, help="Run metadata JSON; defaults to the .meta.json next to --raw.")
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    raw = Path(args.raw)
    records = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line.strip()]
    puzzles = [json.loads(line) for line in Path(args.puzzles).read_text(encoding="utf-8").splitlines() if line.strip()]
    meta_path = Path(args.meta) if args.meta else raw.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    write_all(records, puzzles, meta, Path(args.out))
    print("wrote derived results to", Path(args.out))
