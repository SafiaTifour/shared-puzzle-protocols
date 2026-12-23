"""Protocol implementations and per-task execution for the Shared Puzzle experiment.

Protocols
- oracle: one agent sees both evidence cards (baseline, full info).
- solo: one agent sees only its own evidence card (baseline, partial info; also the
  pre-interaction reference answer used for P3 flips).
- p1: free-form debate, 3 synchronous rounds (opening claim / rebuttal / final answer).
- p2: private structured answers with confidence; deterministic higher-confidence wins.
- p3: evidence-first adjudication; round 1 fact extraction only (conclusion null),
  merged fact table, round 2 synthesis by both agents.
"""
import time

import agents

PROTOCOLS = ["p1", "p2", "p3"]
REGIMES = ["complementary", "noisy"]

P1_ROUND_INSTRUCTIONS = {
    1: "Round 1 of 3 (Opening claim). State your opening conclusion and argue from your evidence.",
    2: "Round 2 of 3 (Rebuttal). Respond to the other agent's arguments from Round 1 and give your current answer.",
    3: "Round 3 of 3 (Final answer). Give your final answer and a one-sentence justification. This final answer will be scored.",
}


def build_tasks(puzzles):
    tasks = []
    for p in puzzles:
        qid = p["id"]

        def add(protocol, regime, agent=None):
            tasks.append({
                "task_index": len(tasks),
                "question_id": qid,
                "protocol": protocol,
                "regime": regime,
                "agent": agent,
            })

        add("oracle", "complementary")
        add("oracle", "noisy")
        add("solo", "complementary", 1)
        add("solo", "complementary", 2)
        add("solo", "noisy", 1)
        add("solo", "noisy", 2)
        add("p1", "complementary")
        add("p2", "complementary")
        add("p3", "complementary")
        add("p1", "noisy")
        add("p2", "noisy")
        add("p3", "noisy")
    return tasks


class Usage:
    def __init__(self):
        self.calls = []
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def add(self, label, result, agent=None, round_no=None):
        self.calls.append({
            "label": label,
            "agent": agent,
            "round": round_no,
            "ok": result["ok"],
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
            "latency_s": result["latency_s"],
            "attempts": result["attempts"],
        })
        self.prompt_tokens += result["prompt_tokens"]
        self.completion_tokens += result["completion_tokens"]

    def as_dict(self):
        return {
            "model_calls": len(self.calls),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "calls": self.calls,
        }


def _base(task, puzzle):
    return {
        "task_index": task["task_index"],
        "question_id": task["question_id"],
        "protocol": task["protocol"],
        "regime": task["regime"],
        "agent": task["agent"],
        "ground_truth": puzzle["ground_truth"],
        "execution_status": "completed",
        "errors": [],
    }


def _fail(rec, usage, result, label, agent=None, round_no=None):
    rec["execution_status"] = "infrastructure_error" if result["error_kind"] == "api_error" else "parsing_error"
    rec["errors"].append({"label": label, "agent": agent, "round": round_no,
                          "error_kind": result["error_kind"], "error": result["error"]})


def _call_field(result):
    return {
        "raw_content": result["raw_content"],
        "prompt_tokens": result["prompt_tokens"],
        "completion_tokens": result["completion_tokens"],
        "attempts": result["attempts"],
        "latency_s": result["latency_s"],
    }


def _finish(rec, usage, started):
    rec.update(usage.as_dict())
    rec["duration_s"] = round(time.perf_counter() - started, 3)
    return rec


def run_oracle(client, puzzle, task):
    started = time.perf_counter()
    rec = _base(task, puzzle)
    usage = Usage()
    user = agents.question_block(puzzle) + "\n\n" + agents.both_evidence(puzzle, task["regime"]) + "\n\nReturn the JSON object."
    r = agents.ask(client, "oracle", user)
    usage.add("oracle", r)
    if not r["ok"]:
        _fail(rec, usage, r, "oracle")
        return _finish(rec, usage, started)
    rec["answer"] = r["parsed"]["conclusion"]
    rec["rationale"] = r["parsed"]["rationale"]
    rec["raw_content"] = r["raw_content"]
    rec["correct"] = rec["answer"] == puzzle["ground_truth"]
    return _finish(rec, usage, started)


def run_solo(client, puzzle, task):
    started = time.perf_counter()
    rec = _base(task, puzzle)
    usage = Usage()
    agent = task["agent"]
    user = (agents.question_block(puzzle) + "\n\n" + agents.evidence_for(puzzle, task["regime"], agent)
            + f"\n\nYou are Agent {agent}. Answer on your own using only your evidence card. Return the JSON object.")
    r = agents.ask(client, "solo", user, agent_label=f"Agent {agent}")
    usage.add("solo", r, agent=agent)
    if not r["ok"]:
        _fail(rec, usage, r, "solo", agent=agent)
        return _finish(rec, usage, started)
    rec["answer"] = r["parsed"]["conclusion"]
    rec["rationale"] = r["parsed"]["rationale"]
    rec["raw_content"] = r["raw_content"]
    rec["correct"] = rec["answer"] == puzzle["ground_truth"]
    return _finish(rec, usage, started)


def _transcript_text(transcript):
    if not transcript:
        return "(no messages yet)"
    lines = []
    for e in transcript:
        lines.append(f"Agent {e['agent']} (Round {e['round']}): {e['message']} [current_answer: {e['current_answer']}]")
    return "\n".join(lines)


def run_p1(client, puzzle, task):
    started = time.perf_counter()
    rec = _base(task, puzzle)
    usage = Usage()
    regime = task["regime"]
    transcript = []
    rounds = []
    for round_no in (1, 2, 3):
        snapshot = _transcript_text(transcript)
        round_messages = {}
        for agent in (1, 2):
            user = (
                agents.question_block(puzzle)
                + "\n\n" + agents.evidence_for(puzzle, regime, agent)
                + "\n\nDebate transcript so far:\n" + snapshot
                + f"\n\n{P1_ROUND_INSTRUCTIONS[round_no]}"
                + f" You are Agent {agent}. Return the JSON object."
            )
            r = agents.ask(client, "p1_debate", user, agent_label=f"Agent {agent}")
            usage.add("p1_debate", r, agent=agent, round_no=round_no)
            if not r["ok"]:
                _fail(rec, usage, r, "p1_debate", agent=agent, round_no=round_no)
                rec["rounds"] = rounds
                return _finish(rec, usage, started)
            msg = {
                "message": r["parsed"]["message"],
                "current_answer": r["parsed"]["current_answer"],
                **_call_field(r),
            }
            round_messages[str(agent)] = msg
            transcript.append({"round": round_no, "agent": agent, "message": msg["message"],
                               "current_answer": msg["current_answer"]})
        rounds.append({"round": round_no, "messages": round_messages})

    rec["rounds"] = rounds
    rec["initial_answers"] = {k: rounds[0]["messages"][k]["current_answer"] for k in ("1", "2")}
    rec["final_answers"] = {k: rounds[2]["messages"][k]["current_answer"] for k in ("1", "2")}
    rec["agreement"] = rec["final_answers"]["1"] == rec["final_answers"]["2"]
    rec["joint_answer"] = rec["final_answers"]["1"] if rec["agreement"] else None
    rec["joint_correct"] = rec["joint_answer"] == puzzle["ground_truth"]
    return _finish(rec, usage, started)


def run_p2(client, puzzle, task):
    started = time.perf_counter()
    rec = _base(task, puzzle)
    usage = Usage()
    regime = task["regime"]
    agent_out = {}
    for agent in (1, 2):
        user = (
            agents.question_block(puzzle)
            + "\n\n" + agents.evidence_for(puzzle, regime, agent)
            + f"\n\nYou are Agent {agent}. Answer independently. Return the JSON object."
        )
        r = agents.ask(client, "p2_confidence", user, agent_label=f"Agent {agent}")
        usage.add("p2_confidence", r, agent=agent, round_no=1)
        if not r["ok"]:
            _fail(rec, usage, r, "p2_confidence", agent=agent, round_no=1)
            rec["agents"] = agent_out
            return _finish(rec, usage, started)
        agent_out[str(agent)] = {
            "conclusion": r["parsed"]["conclusion"],
            "confidence": float(r["parsed"]["confidence"]),
            "raw_rationale": r["parsed"]["raw_rationale"],
            **_call_field(r),
        }
    rec["agents"] = agent_out
    c1, c2 = agent_out["1"]["confidence"], agent_out["2"]["confidence"]
    q1, q2 = agent_out["1"]["conclusion"], agent_out["2"]["conclusion"]
    rec["final_answers"] = {"1": q1, "2": q2}
    rec["agreement"] = q1 == q2
    if q1 == q2:
        winner, joint = 1, q1
    elif c1 > c2:
        winner, joint = 1, q1
    elif c2 > c1:
        winner, joint = 2, q2
    else:
        winner, joint = None, None
    rec["aggregator"] = {
        "rule": "higher confidence wins; exact confidence ties between differing conclusions yield no joint answer (no consensus)",
        "confidence_1": c1,
        "confidence_2": c2,
        "tie": c1 == c2,
        "winner_agent": winner,
    }
    rec["joint_answer"] = joint
    rec["joint_correct"] = joint == puzzle["ground_truth"] if joint is not None else False
    return _finish(rec, usage, started)


def run_p3(client, puzzle, task):
    started = time.perf_counter()
    rec = _base(task, puzzle)
    usage = Usage()
    regime = task["regime"]
    facts = {}
    for agent in (1, 2):
        user = (
            agents.question_block(puzzle)
            + "\n\n" + agents.evidence_for(puzzle, regime, agent)
            + f"\n\nYou are Agent {agent}. Round 1 (fact extraction only): return the JSON object."
        )
        r = agents.ask(client, "p3_facts", user, agent_label=f"Agent {agent}")
        usage.add("p3_facts", r, agent=agent, round_no=1)
        if not r["ok"]:
            _fail(rec, usage, r, "p3_facts", agent=agent, round_no=1)
            rec["facts"] = facts
            return _finish(rec, usage, started)
        facts[str(agent)] = {
            "extracted_facts": [s for s in r["parsed"]["extracted_facts"] if isinstance(s, str) and s.strip()],
            "conclusion_field": r["parsed"].get("conclusion"),
            **_call_field(r),
        }
    merge_lines = ["Merged fact table (facts extracted in Round 1; no conclusions were stated):", "Agent 1 facts:"]
    merge_lines += [f"- {f}" for f in facts["1"]["extracted_facts"]]
    merge_lines += ["Agent 2 facts:"]
    merge_lines += [f"- {f}" for f in facts["2"]["extracted_facts"]]
    merged = "\n".join(merge_lines)

    final = {}
    for agent in (1, 2):
        user = (
            agents.question_block(puzzle)
            + "\n\n" + merged
            + f"\n\nYou are Agent {agent}. Round 2 (synthesis): return the JSON object."
        )
        r = agents.ask(client, "p3_synthesis", user, agent_label=f"Agent {agent}")
        usage.add("p3_synthesis", r, agent=agent, round_no=2)
        if not r["ok"]:
            _fail(rec, usage, r, "p3_synthesis", agent=agent, round_no=2)
            rec["facts"] = facts
            rec["merged_fact_table"] = merged
            rec["final"] = final
            return _finish(rec, usage, started)
        final[str(agent)] = {
            "reasoning": r["parsed"]["reasoning"],
            "conclusion": r["parsed"]["conclusion"],
            **_call_field(r),
        }

    rec["facts"] = facts
    rec["merged_fact_table"] = merged
    rec["final"] = final
    rec["final_answers"] = {k: final[k]["conclusion"] for k in ("1", "2")}
    rec["agreement"] = rec["final_answers"]["1"] == rec["final_answers"]["2"]
    rec["joint_answer"] = rec["final_answers"]["1"] if rec["agreement"] else None
    rec["joint_correct"] = rec["joint_answer"] == puzzle["ground_truth"]
    return _finish(rec, usage, started)


def execute_task(client, puzzle, task):
    protocol = task["protocol"]
    try:
        if protocol == "oracle":
            return run_oracle(client, puzzle, task)
        if protocol == "solo":
            return run_solo(client, puzzle, task)
        if protocol == "p1":
            return run_p1(client, puzzle, task)
        if protocol == "p2":
            return run_p2(client, puzzle, task)
        if protocol == "p3":
            return run_p3(client, puzzle, task)
        raise ValueError(protocol)
    except Exception as exc:  # unexpected bug: record rather than lose the run
        rec = _base(task, puzzle)
        rec["execution_status"] = "internal_error"
        rec["errors"].append({"label": protocol, "error": {"type": type(exc).__name__, "message": str(exc)}})
        rec.update({"model_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                    "calls": [], "duration_s": 0.0})
        return rec
