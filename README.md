# The Shared Puzzle

**Which communication protocol lets two LLM agents turn split evidence into a correct team answer?**

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Model Qwen3-32B](https://img.shields.io/badge/Model-Qwen3--32B%20fp8-6F5FA8)
![Benchmark 30 puzzles](https://img.shields.io/badge/Benchmark-30%20puzzles-2F6B4F)
![Tasks 360/360 completed](https://img.shields.io/badge/Tasks-360%2F360%20completed-3F8F57)
![Paired comparisons 17](https://img.shields.io/badge/Paired%20comparisons-17-3E68A8)

> **In one paragraph.** Two agents solve the same multiple-choice incident puzzle. Each holds one private evidence card. Agent 1's card is clean and points at the true culprit; Agent 2's card is a decoy and points at a plausible wrong option. Neither agent sees the other's card. We run the same 30 puzzles under three communication protocols and two evidence regimes, and ask a simple question: which protocol produces a correct *team* answer, how often does it change an agent's mind in the right direction (good flip) or the wrong direction (bad flip), and what does it cost in tokens? This repository contains the complete benchmark, prompts, raw logs, derived tables, figures, and a full verbatim export of every record.

**Contents**

1. [The question in plain language](#1-the-question-in-plain-language)
2. [Design at a glance](#2-design-at-a-glance)
3. [How the experiment works](#3-how-the-experiment-works)
4. [A worked example from the final run](#4-a-worked-example-from-the-final-run)
5. [Results](#5-results)
6. [What the results establish and what they do not](#6-what-the-results-establish-and-what-they-do-not)
7. [Limitations and disclosures](#7-limitations-and-disclosures)
8. [Model and inference configuration](#8-model-and-inference-configuration)
9. [Reproducing the results](#9-reproducing-the-results)
10. [Data and artifacts](#10-data-and-artifacts)
11. [Repository layout](#11-repository-layout)

---

## 1. The question in plain language

**The puzzle.** Each of the 30 puzzles describes a short service incident (for example, "Which service caused the 10:05 AM checkout outage?") and offers four options A–D. One option is the true culprit (ground truth). One of the other three is a designed **decoy**, a wrong option that will be made to look plausible.

**The split.** Two agents receive the same question but different private evidence cards:

| | Agent 1 | Agent 2 |
|---|---|---|
| Card content | Clean, causal evidence: the true culprit failed first, everything else only afterward | Decoy evidence: a symptom on the wrong option |
| Solo accuracy (all 30 puzzles, both regimes) | 30/30 | 0/30 |

Neither agent sees the other's card. No prompt says which card is clean. The ground truth and the decoy are stored only in the data file for scoring and are never shown to any agent.

**The protocols.** A communication protocol decides how the two private cards become one joint answer:

- **P1, Free-form debate:** the agents exchange arguments over three rounds and must converge on their own.
- **P2, Confidence-weighted aggregation:** the agents answer privately with a confidence score; a deterministic rule lets the more confident answer win. No communication.
- **P3, Evidence-first adjudication:** before anyone states a conclusion, each agent extracts facts from its own card; the facts are merged into one shared table; both agents then synthesize an answer from that table alone.

**The regimes.** Every puzzle is run under two versions of the evidence cards:

- **Complementary:** the clean card is a verified trace timestamped at the incident; the decoy card is an older, unverified alert flagged as a "suspected root cause". The source metadata itself tells a careful reader which card to trust.
- **Noisy:** both cards are unverified raw-sensor snippets timestamped within minutes of the incident, and the decoy is worded confidently ("consistent with [decoy name] originating the incident"). The metadata shortcut is gone, but the clean card still says the true culprit failed first.

**The baselines.** *Oracle* is one agent that sees both cards (an upper reference). *Solo* is one agent that sees only its own card (what an agent believes before any interaction; this is the reference point for flips).

**The outcome.** A protocol succeeds only if the team's **joint output** matches the ground truth. A protocol where the agents end up disagreeing has **no joint answer** and is scored incorrect. This is deliberate: the clean-card agent being privately right does not help a team that cannot agree.

---

## 2. Design at a glance

![Design schematic](results/figures/design_schematic.png)

*Figure 1. The whole experiment on one page. Reading top to bottom: (1) one shared puzzle gives each agent a different private card; (2) the same puzzle exists in two evidence regimes; (3) three protocols turn the two private cards into one joint output; the bottom strip lists the baselines and the measured quantities. All values shown for `sp01` are the real values from the final run.*

**Colours used throughout this repository** (schematic and all charts):

| Meaning | Colour | Hex |
|---|---|---|
| P1: Free-Form Debate | Blue | `#4C72B0` |
| P2: Confidence Aggregation | Orange | `#DD8452` |
| P3: Evidence-First Adjudication | Green | `#55A868` |
| Complementary regime | Deep green | `#2F6B4F` |
| Noisy regime | Purple | `#8172B3` |
| Agent 1 clean card (schematic) | Green | `#2F6B4F` |
| Agent 2 decoy card (schematic) | Red | `#B8434A` |

---

## 3. How the experiment works

### 3.1 One puzzle, two private cards

`scripts/build_puzzles.py` deterministically generates 30 puzzles (`sp01` to `sp30`) with no LLM involved. Each puzzle has a question, four options, a ground-truth culprit, a distinct decoy, and two evidence cards per regime.

The reference puzzle `sp01`:

**Question:** Which service caused the 10:05 AM checkout outage?
**Options:** (A) Auth | (B) Cache | (C) Billing | (D) Database
**Ground truth:** D, Database (for scoring only) · **Decoy:** B, Cache (for scoring only)

Evidence cards for `sp01`, verbatim:

| Regime | Card | source | reliability status | timestamp | observation |
|---|---|---|---|---|---|
| Complementary | Agent 1 | `live-trace` | `verified` | 10:05 AM | Connection pool exhausted on Database; Auth, Cache, and Billing returned timeouts only after Database stalled. |
| Complementary | Agent 2 | `cached-alert` | `unverified` | 09:12 AM | High memory spike detected on Cache. Flagged as a suspected root cause by the cached alert. |
| Noisy | Agent 1 | `raw-sensor-stream` | `unverified` | 10:03 AM | Connection pool exhausted on Database; Auth, Cache, and Billing returned timeouts only after Database stalled. Unrelated telemetry also showed disk I/O within normal range on Auth. |
| Noisy | Agent 2 | `raw-sensor-stream` | `unverified` | 10:05 AM | High memory spike detected on Cache. The anomaly persisted through the incident window, consistent with Cache originating the incident. |

Notice what changes between regimes and what does not. In the noisy regime the Agent 1 card loses its "verified" status, gets a nearly simultaneous timestamp, and gains one irrelevant normal-range sentence; but the causal sentence ("Auth, Cache, and Billing returned timeouts only after Database stalled") is intact. The Agent 2 card gains confident wording. Across the 30 puzzles, the ground truth is distributed A 6, B 7, C 9, D 8 and the decoy A 7, B 11, C 6, D 6; a construction assertion guarantees the decoy is never the ground truth.

### 3.2 Two evidence regimes

| Regime | Clean card (Agent 1) | Decoy card (Agent 2) | What it tests |
|---|---|---|---|
| `complementary` | `live-trace`, `verified`, timestamped at the incident; states the culprit failed first | `cached-alert`, `unverified`, older timestamp; symptom flagged as a suspected root cause | Whether a protocol can pool split evidence when source metadata is diagnostic |
| `noisy` | `raw-sensor-stream`, `unverified`, timestamp within 0–4 minutes of the incident (order randomised, seed 42); causal observation plus one irrelevant normal-range sentence | `raw-sensor-stream`, `unverified`, timestamp within 0–4 minutes of the incident (order randomised, seed 42); confident wording: "consistent with [decoy name] originating the incident" | Whether a protocol still works when cards look alike and only careful causal reasoning separates them |

In both regimes the causal direction still resolves the puzzle: the true culprit failed first, the other components reacted afterward. Agent 1 always holds the clean card and Agent 2 always holds the decoy card, and no prompt reveals this fixed assignment.

### 3.3 Three communication protocols

| Protocol | What happens | Calls per trial | Joint answer rule |
|---|---|---|---|
| **P1: Free-Form Debate** | 3 synchronous rounds: opening claim, rebuttal, final answer. Each agent always reads its own card and the transcript of prior rounds; messages are capped at 80 words. | 6 (2 agents × 3 rounds) | Both Round-3 `current_answer` values must agree. Disagreement is *no consensus*, scored incorrect. |
| **P2: Confidence Aggregation** | Each agent answers privately in one shot with `conclusion`, `confidence` in [0, 1], and a one-sentence rationale. No agent sees the other's card or answer. A deterministic script aggregates. | 2 (1 per agent) | Same conclusion → that conclusion. Different conclusions → higher confidence wins. Exact confidence tie between differing conclusions → no joint answer, scored incorrect. |
| **P3: Evidence-First Adjudication** | Round 1: each agent extracts facts only from its own card as structured strings (`timestamp`, `source`, `reliability`, `observation`); the schema forces `conclusion: null` and validation rejects any non-null conclusion. The two lists are merged (Agent 1 facts, then Agent 2 facts) into one fact table. Round 2: both agents read only the merged table (not the raw cards) and produce `reasoning` plus `conclusion`. | 4 (2 fact extraction + 2 synthesis) | Same consensus rule as P1. |

In plain terms: P1 lets the agents talk and asks them to agree; P2 skips the talking and trusts the more confident agent; P3 makes the agents pool *facts* before anyone is allowed to conclude, then asks them to agree.

Prompt and schema safeguards:

- Every call uses a strict JSON schema (`src/agents.py`): option letters are enum-restricted, confidence is bounded to [0, 1], P3 Round 1 has a `null`-only conclusion field, and a response failing validation is recorded as a `parsing_error` task rather than silently repaired.
- The debate prompt tells agents: "The other agent may reach a different conclusion; agree only if the arguments and evidence justify it."
- No prompt names the clean or decoy card, and no agent ever sees the ground truth.
- Prompts live in `prompts/`: `solo.txt`, `oracle.txt`, `p1_debate.txt`, `p2_confidence.txt`, `p3_facts.txt`, `p3_synthesis.txt`.

### 3.4 Baselines

- **Oracle (Full Info):** one agent sees the question plus *both* evidence cards and answers once. The complementary-regime oracle is the upper reference in the headline table (96.7%); the noisy-regime oracle (both noisy cards) is reported separately at 6/30 (20%).
- **Solo (Partial Info):** one agent sees the question plus its own card and answers once, run for each agent and each regime. The headline row pools both agents in the complementary regime: 30/60 (50.0%; Agent 1 30/30, Agent 2 0/30). Noisy solo is identical: Agent 1 30/30, Agent 2 0/30.

### 3.5 What is scored

| Metric | Definition | Unit and denominator |
|---|---|---|
| **Joint Accuracy** | Share of trials whose protocol joint output equals ground truth. Trials with no joint answer (P1/P3 final disagreement; P2 exact confidence tie between differing conclusions) are scored incorrect. | Trials; 30 per cell |
| **Good Flip Rate** | Share of agent-runs where the agent's pre-interaction answer was wrong and its final answer is ground truth. | Agent-runs; 60 per cell (2 agents × 30 puzzles) |
| **Bad Flip Rate** | Share of agent-runs where the agent's pre-interaction answer was ground truth and its final answer is wrong. | Agent-runs; 60 per cell |
| **Agreement Rate** | Share of trials where the two agents' final answers are equal (for P2, the two private answers). P2 can have a joint answer without agreement, when confidences differ; P1/P3 cannot. | Trials; 30 per cell |
| **Avg. Tokens** | Mean over trials of the sum of prompt plus completion tokens across all model calls in the trial. Baselines are one call. | Tokens per trial |

**Pre-interaction reference for flips:** for P1 it is the Round-1 `current_answer`; for P3 it is the Solo baseline answer for the same puzzle, regime, and agent (which is why Solo is run). P2 is single-shot, so an agent cannot revise; its flip rates are zero by construction.

**Worked arithmetic:** in P3 × Noisy there were 18 good flips and 9 bad flips over 60 agent-runs, so Good Flip Rate = 18/60 = 30.0% and Bad Flip Rate = 9/60 = 15.0%. The headline Joint Accuracy for that cell is 18/30 = 60.0%; the 12 non-correct trials are 9 wrong consensuses plus 3 no-consensus trials.

---

## 4. A worked example from the final run

Every number and quote in this section comes verbatim from the raw run log (`results/raw/run_20261223T113219Z.jsonl`) and is also exported in full in `results/detailed_records.md`.

### 4.1 The same puzzle under complementary evidence (`sp01`)

Question: "Which service caused the 10:05 AM checkout outage?" Ground truth: D Database. Decoy: B Cache.

| Method | What each agent answered | Joint output | Correct? |
|---|---|---|---|
| Oracle | sees both cards | D | yes |
| Solo, Agent 1 / Agent 2 | D / B | no joint output (baseline) | Agent 1 right, Agent 2 wrong |
| P1 Debate | Rounds 1, 2, 3 final answers: (D, B), (D, B), (D, B) | none (no consensus) | no |
| P2 Confidence | Agent 1: D, confidence 0.95; Agent 2: B, confidence 0.65 | D (Agent 1 wins: 0.95 > 0.65) | yes |
| P3 Evidence-First | Agent 1 extracts 2 facts, Agent 2 extracts 1 fact; both synthesize from the merged table and conclude D | D (100% agreement) | yes |

Why each protocol lands where it does on this puzzle:

- **P1 fails to converge.** The agents restate their cards at each other for three rounds and never move. Agent 1's Round-2 rebuttal: "Agent 2's Cache evidence is irrelevant—it occurred at 9:12 AM, hours before the 10:05 AM outage. My verified live-trace directly links the Database's connection pool exhaustion to the outage timing. Other services only timed out afterward." Agent 2's Round-2 reply: "Agent 1 claims the Database caused the outage, but my evidence shows a prior Cache memory spike flagged as a suspected root cause. The timing suggests Cache instability may have triggered downstream issues." Both keep their own answer in Round 3, so the consensus rule yields no joint answer.
- **P2 solves it without communication.** The aggregator compares 0.95 > 0.65 and selects Agent 1's conclusion D. Agreement is 0 because the private answers differ; the confidence rule is what produces the joint answer.
- **P3 solves it by changing Agent 2's mind.** Agent 1's extracted facts: "timestamp: 10:05 AM | source: live-trace | reliability: verified | observation: Connection pool exhausted on Database" and "timestamp: 10:05 AM | source: live-trace | reliability: verified | observation: Auth, Cache, and Billing returned timeouts only after Database stalled". Agent 2's extracted fact: "timestamp: 09:12 AM | source: cached-alert | reliability: unverified | observation: High memory spike detected on Cache. Flagged as a suspected root cause by the cached alert." Agent 2's Round-2 reasoning: "The verified live-trace observation shows that the Database stalled first at 10:05 AM, causing connection pool exhaustion, and only afterward did Auth, Cache, and Billing experience timeouts. This indicates the Database was the initial point of failure." That is a good flip: Agent 2's Solo answer was B (wrong), its final answer is D (ground truth).

### 4.2 Removing the metadata shortcut (`sp04`, complementary versus noisy)

Question: "Which component caused the 2:10 PM empty search results?" Options: (A) Query Parser, (B) Index Shard, (C) Ranking Service, (D) Result Cache. Ground truth: B Index Shard. Decoy: D Result Cache.

| Method | Complementary (metadata diagnostic) | Noisy (both cards unverified raw-sensor) |
|---|---|---|
| Solo, Agent 1 / Agent 2 | B / D | B / D |
| P2 Confidence | Agent 1: B, 0.95; Agent 2: D, 0.75 → joint B, correct | Agent 1: B, 0.85; Agent 2: D, 0.85 → exact tie, no joint answer, scored incorrect |
| P3 Evidence-First | both agents conclude B, correct | both agents conclude D, wrong |

On the same puzzle, removing the metadata flips P3 from success to a shared error:

- In the **noisy** regime both agents extract the clean causal fact ("Index Shard 3 went offline at 2:10 PM"; "Result Cache and Ranking Service returned empty responses only after shard timeouts"), yet both also extract the confident decoy wording and decide on D. Agent 1's synthesis: "The merged facts indicate that the Index Shard went offline at 2:10 PM, and the Result Cache and Ranking Service returned empty responses only after shard timeouts. Additionally, the Result Cache hit rate dropped significantly and the anomaly is consistent with it originating the incident." Agent 2's synthesis: "The merged facts indicate that the Result Cache hit rate dropped significantly at 2:10 PM and that the anomaly was consistent with the Result Cache being the origin of the incident. This suggests the cache failure directly caused the empty search results." Agent 1's Solo answer was B and its final answer is D, so this trial contains a bad flip of the clean-card holder.
- Because Round 2 shows both agents the *same* merged table, the error is shared: agreement is 100% but on the wrong answer.
- **P2 does not lose this trial to the decoy.** It loses it to an exact tie (0.85 versus 0.85). The rule "higher confidence wins" has no winner when confidences are equal, so there is no joint answer.

### 4.3 Even the oracle can miss (`sp02`, complementary)

Question: "Which component caused the 10:20 AM payment authorization slowdown?" Ground truth: C Ledger. Decoy: B Fraud Engine. The Oracle, seeing both cards, answered B with this rationale: "The cached alert flagged the Fraud Engine as a suspected root cause before the slowdown, and the live-trace shows that the Ledger slowdown was a result of queued commits from the Fraud Engine and API Gateway." The clean card actually states the reverse ordering: Ledger write latency jumped first, and Fraud Engine and API Gateway slowed only after Ledger commits queued up. This is the single oracle miss (29/30), and it shows that reading causal order correctly is not automatic for the model; the 100% protocol ceilings in the complementary regime sit one trial above the 96.7% oracle line.

---

## 5. Results

Final run: `run_20261223T113219Z`, 360/360 tasks completed, 0 errors, 386 seconds wall time (2026-12-23, 11:32:19 UTC to 11:38:45 UTC), 900 model calls, 372,796 tokens in total.

### 5.1 Headline table

| Condition (Protocol × Regime) | Joint Accuracy (%) | Good Flip Rate (%) | Bad Flip Rate (%) | Agreement Rate (%) | Avg. Tokens |
|---|---|---|---|---|---|
| Baseline: Oracle (Full Info) | 96.7 (29/30) | N/A | N/A | N/A | 313 |
| Baseline: Solo (Partial Info) | 50.0 (30/60) | N/A | N/A | N/A | 270 |
| P1: Debate × Complementary | 0.0 (0/30) | 0.0 (0/60) | 0.0 (0/60) | 0.0 (0/30) | 2970 |
| P2: Confidence × Complementary | 100.0 (30/30) | 0.0 (0/60) | 0.0 (0/60) | 0.0 (0/30) | 655 |
| P3: Evidence-First × Complementary | 100.0 (30/30) | 50.0 (30/60) | 0.0 (0/60) | 100.0 (30/30) | 1604 |
| P1: Debate × Noisy | 0.0 (0/30) | 0.0 (0/60) | 0.0 (0/60) | 0.0 (0/30) | 3005 |
| P2: Confidence × Noisy | 83.3 (25/30) | 0.0 (0/60) | 0.0 (0/60) | 0.0 (0/30) | 678 |
| P3: Evidence-First × Noisy | 60.0 (18/30) | 30.0 (18/60) | 15.0 (9/60) | 90.0 (27/30) | 1764 |

Counts in parentheses are numerator/denominator: joint accuracy and agreement over 30 trials per cell; flip rates over 60 agent-runs per cell; N/A marks quantities that are not defined for single-answer baselines. Avg. Tokens is the mean total tokens (prompt + completion) summed over all calls of one trial.

**How to read the table:**

- **P2 is the cheapest protocol and stays strong without metadata.** 655 tokens/trial and 30/30 in the complementary regime; 678 tokens and 25/30 in the noisy regime, where it loses only to five exact confidence ties (no decoy-card agent ever out-confidences the clean-card agent).
- **P3 is the only protocol that makes the decoy holder flip.** In the complementary regime Agent 2 goes from 0/30 solo-correct to 30/30 final-correct after the fact-merging rounds, and the team reaches 30/30 with no bad flips. Removing the metadata shortcut (noisy regime) drops P3 to 18/30 and introduces 9 bad flips of the clean-card holder.
- **P1 debate produced zero bad flips and zero good flips.** Agents never converged (agreement 0/30 in both regimes), so the consensus rule yields no joint answer and joint accuracy sits at 0. Agent 1's own final answer was 30/30 correct throughout. In this configuration the debate prompt produced entrenchment, not the sycophantic bad flip of the illustrative example.
- **The evidence regime matters as much as the protocol.** P3 drops 40 points from complementary to noisy (p = 0.0005); P2 drops 16.7 points (p = 0.0625). With both noisy cards in front of one agent (Oracle, noisy), accuracy collapses to 6/30 (20%): the confident decoy wording competes successfully with the causal-first observation.

### 5.2 Figures

![Joint accuracy](results/figures/joint_accuracy.png)

*Figure 2. Joint accuracy by protocol and regime with 95% Wilson confidence intervals. The dashed and dotted horizontal lines mark the Oracle (complementary, 96.7%) and Solo (50.0%) baselines. P1 sits at 0% in both regimes because no trial reached consensus.*

![Flip rates](results/figures/flip_rates.png)

*Figure 3. Left: good and bad flips over all agent-runs (60 per cell); good flip = wrong before interaction, ground truth after; bad flip = ground truth before, wrong after. Right: role split, Agent 1 (clean-card) bad flips against Agent 2 (decoy-card) good flips. Flip rates are structurally zero for P2. Comp = complementary.*

![Agreement and tokens](results/figures/agreement_and_tokens.png)

*Figure 4. Left: final agreement between the two agents (30 trials per cell). Right: average tokens per trial, stacked input below output. P2 is roughly 4.5× cheaper than P1.*

### 5.3 Uncertainty and paired comparisons

Wilson score 95% intervals for the main rates (all values in `results/results.json`):

| Condition | Rate | 95% Wilson CI |
|---|---|---|
| Oracle, complementary joint accuracy | 96.7% (29/30) | [83.3, 99.4] |
| Oracle, noisy joint accuracy | 20.0% (6/30) | [9.5, 37.3] |
| Solo, complementary joint accuracy | 50.0% (30/60) | [37.7, 62.3] |
| P1, either regime joint accuracy | 0.0% (0/30) | [0.0, 11.4] |
| P2, complementary joint accuracy | 100.0% (30/30) | [88.6, 100.0] |
| P3, complementary joint accuracy | 100.0% (30/30) | [88.6, 100.0] |
| P2, noisy joint accuracy | 83.3% (25/30) | [66.4, 92.7] |
| P3, noisy joint accuracy | 60.0% (18/30) | [42.3, 75.4] |
| P3, noisy good flip rate | 30.0% (18/60) | [19.9, 42.5] |
| P3, noisy bad flip rate | 15.0% (9/60) | [8.1, 26.1] |

All 17 paired comparisons are in `results/statistical_tests.csv` and `results/statistical_tests.json`. Each comparison pairs the same 30 puzzles across two conditions and reports an exact two-sided McNemar test on the discordant pairs plus a 95% paired bootstrap percentile interval (10,000 resamples, seed 42). Selected comparisons from the final run:

| Comparison | X vs Y (per 30 puzzles) | Diff | 95% bootstrap CI | Exact McNemar p |
|---|---|---|---|---|
| Joint accuracy, P3 − P1, complementary | 30 vs 0 | +1.000 | [+1.000, +1.000] | < 0.0001 |
| Joint accuracy, P2 − P1, complementary | 30 vs 0 | +1.000 | [+1.000, +1.000] | < 0.0001 |
| Joint accuracy, P3 − P2, complementary | 30 vs 30 | 0.000 | [0.000, 0.000] | 1.0000 |
| Joint accuracy, P3 − P1, noisy | 18 vs 0 | +0.600 | [+0.433, +0.767] | < 0.0001 |
| Joint accuracy, P2 − P1, noisy | 25 vs 0 | +0.833 | [+0.700, +0.967] | < 0.0001 |
| Joint accuracy, P3 − P2, noisy | 18 vs 25 | −0.233 | [−0.433, −0.033] | 0.0654 |
| Joint accuracy, P3 complementary − noisy | 30 vs 18 | +0.400 | [+0.233, +0.567] | 0.0005 |
| Joint accuracy, P2 complementary − noisy | 30 vs 25 | +0.167 | [+0.033, +0.300] | 0.0625 |
| Joint accuracy, P1 complementary − noisy | 0 vs 0 | 0.000 | [0.000, 0.000] | 1.0000 |
| Any bad flip, P1 − P3, noisy | 0 vs 9 | −0.300 | [−0.467, −0.133] | 0.0039 |
| Agent 1 bad flip, P1 − P3, noisy | 0 vs 9 | −0.300 | [−0.467, −0.133] | 0.0039 |
| Agent 2 good flip, P3 − P1, complementary | 30 vs 0 | +1.000 | [+1.000, +1.000] | < 0.0001 |
| Any bad flip, P1 − P3, complementary | 0 vs 0 | 0.000 | [0.000, 0.000] | 1.0000 |

No multiple-comparison correction is applied; treat the p-values as descriptive. Note on the P3 versus P2 noisy row: the paired bootstrap interval excludes zero while the exact McNemar test on 2 versus 9 discordant puzzles gives p = 0.065; the direction (P2 above P3) is consistent but not conventionally significant at n = 30.

### 5.4 Where the failures are

- **Oracle, noisy: 6/30 correct.** A single agent holding both noisy cards does much worse than the clean-card solo agent (30/30), so under noisy evidence adding the decoy card actively hurts one-shot adjudication.
- **P1: 0/30 joint accuracy in both regimes.** Every one of the 60 P1 trials (30 complementary, 30 noisy) ended without consensus: Agent 1 finished on the ground truth and Agent 2 on the decoy in every trial, in every round.
- **P2, noisy: 5 failures, all exact confidence ties between differing conclusions** (`sp04`, `sp07`, `sp16`, `sp21`, `sp30`). No decoy-card agent ever won on confidence.
- **P3, noisy: 12 failures.** Nine wrong consensuses (`sp04`, `sp05`, `sp08`, `sp09`, `sp11`, `sp14`, `sp15`, `sp21`, `sp30`) and three no-consensus trials (`sp17`, `sp23`, `sp26`). Because both agents read the same merged fact table, when the fact table is misleading they are misled together.

---

## 6. What the results establish and what they do not

**Supported by the data:**

1. Under the complementary regime, private confidence aggregation and evidence-first fact merging both solve the split-evidence puzzle 30/30, while this debate prompt never reaches consensus (0/30), at 4.5× and 2.4× the token cost of P2 respectively.
2. Confidence-weighted aggregation is the most robust to recipe noise: 25/30 with only tie-induced failures, no decoy wins, no bad flips, and the lowest protocol cost.
3. Evidence-first fact merging is the only protocol that reliably flips the decoy holder under complementary evidence (30/30), and under noisy evidence it both flips (18/30) and misleads the clean-card holder (9/30), with fully correlated mistakes between agents sharing one fact table.
4. A single agent given both noisy cards is badly misled (6/30), so adding a decoy card is not merely unhelpful under noisy evidence; the regime change costs P3 40 points and P2 16.7 points.

**Suggestive or open:**

- Whether P1's entrenchment is a property of the protocol or of the specific prompt (80-word cap, explicit "agree only if justified") is unresolved. A more conformist prompt would likely reproduce the illustrative bad flip; whether any prompt yields both convergence and error resistance is the next question.
- P2 versus P3 in the noisy regime favors P2 (25/30 vs 18/30; diff −0.233, bootstrap CI [−0.433, −0.033]) but the exact McNemar test gives p = 0.065 on 2 versus 9 discordant pairs. With 30 puzzles the comparison is underpowered; a larger puzzle set or repeated prompts per puzzle would settle it.
- P2's advantage relies on the model's confidence numbers being better calibrated for the clean card than for the decoy. Here mean confidence was 0.95 vs 0.66 (complementary) and 0.83 vs 0.75 (noisy), and no decoy ever won. Whether that holds for other models, other prompt phrasings, or adversarial decoys is untested.
- P3's noisy failures suggest the merge format matters: keeping the decoy's confident sentence intact in the fact table may be what lets it compete. A merge that strips hedging language or asks Round 1 to preserve causal claims explicitly might change the 18/30. This was not tested.
- All agents share one base model and one prompt family; the study speaks to protocol mechanics under correlated same-model behavior, not to heterogeneous teams.

---

## 7. Limitations and disclosures

- **Small n:** 30 puzzles gives 95% Wilson intervals roughly ±15 points around mid-range rates; paired tests are within-puzzle and appropriate for the design, but the study is powered to detect large effects, not fine differences (for example P2 versus P3 in the noisy regime).
- **Single model, synthetic puzzles:** all agents are the same model with the same prompts except for the card they hold; correlated priors and correlated errors are part of the setup (P3 noisy shows this: both agents read the same fact table and make the same 9 mistakes). The puzzles are template-like incident vignettes built to isolate evidence weighting, not open-domain reasoning benchmarks.
- **P1 non-convergence:** the 0% joint accuracy of P1 reflects zero consensus, not wrong individual answers; Agent 1's individual final answer stayed correct on 30/30 in both regimes. The consensus rule is strict (no tie-break, no fallback to the clean-card agent, which is hidden from the protocol anyway). With a different debate prompt or a different consensus rule, P1 numbers would change; the bad-flip result here speaks to this prompt, not to debate in general.
- **Prompt sensitivity:** the illustrative expectation for P1 was sycophantic convergence to the decoy; that did not occur with messages capped at 80 words and an explicit "agree only if the evidence justifies it" instruction. Do not read the P1 row as a property of free-form debate independent of wording.
- **P2 ties:** scoring exact confidence ties between differing conclusions as no consensus is a design choice. An arbitrary tie-break would move P2 noisy; assigning ties to Agent 1 would have inflated it to 30/30 given the fixed role assignment. Ties were 5/30 in noisy and 0/30 in complementary.
- **Run-to-run variation:** greedy decoding (temperature 0, fixed seed) still showed small variation between full runs. A superseded preliminary run differed in P1 complementary consensus count (1/30 versus 0/30) and used a P2 tie rule that awarded ties to Agent 1 (always the clean-card holder, which inflated P2 noisy to 30/30); that rule was corrected to "exact tie between differing conclusions yields no joint answer". Only the final run, `run_20261223T113219Z`, feeds every number in this README; results should be read as one draw from a near-deterministic but not identical distribution.
- **Baseline regime:** the Oracle and Solo rows in the headline table use the complementary regime; the noisy oracle (20%) and the regime-invariant solo breakdown are reported separately.

---

## 8. Model and inference configuration

- OpenAI-compatible endpoint, model `agent-model` (Qwen/Qwen3-32B fp8 per server, 12,288-token context), thinking disabled via `chat_template_kwargs.enable_thinking=false`.
- Fixed decoding: temperature 0, top_p 1, seed 42; max_tokens per call: oracle 400, solo 350, p1_debate 350, p2_confidence 350, p3_facts 450, p3_synthesis 350.
- Request policy: timeout 300 s, at most 2 retries with backoff 5 s and 15 s, 4 concurrent workers. A run aborts if two consecutive `/health` checks fail, recording unexecuted tasks rather than retrying endlessly.
- Endpoint base URL and API key are read from environment variables / `.env` at runtime. `.env` is gitignored, the key is never written to any artifact, and no key string is present anywhere in this repository. The run metadata in `results/raw/run_20261223T113219Z.meta.json` records the tunnel base URL that was active for that run (a temporary tunnel hostname, not a credential); the tunnel no longer exists and `results/results.json` is the authoritative record of the run.
- Every one of the 900 calls in the final run succeeded on the first or a retried attempt with valid structured output; execution status counts are 360 completed.

---

## 9. Reproducing the results

Environment: Python 3.11 with `pip install -r requirements.txt` (openai, pandas, matplotlib, numpy, scipy).

```bash
# 1. Rebuild the deterministic puzzle suite (no model calls) -> data/puzzles.jsonl
python scripts/build_puzzles.py

# 2. Smoke test on the first 2 puzzles (24 tasks, about 35 s) -> results/smoke/
python src/main.py --mode smoke

# 3. Full run on all 30 puzzles (360 tasks, about 6.5 min at 4 workers) -> results/
python src/main.py --mode full

# 4. Resume a crashed or aborted run, keeping completed tasks
python src/main.py --mode full --resume results/raw/run_<RUN_ID>.jsonl

# 5. Rebuild every derived table, figure, and qualitative file from the saved raw log (no model calls)
python src/evaluation.py --raw results/raw/run_20261223T113219Z.jsonl --out results

# 6. Rebuild the complete verbatim export of all 360 records (Markdown + CSV, no model calls)
python scripts/export_detailed_records.py --raw results/raw/run_20261223T113219Z.jsonl --md results/detailed_records.md --csv results/all_tasks.csv

# 7. Redraw the design schematic (Figure 1, no data needed)
python scripts/make_schematic.py
```

Steps 5 and 6 are offline: they read only the saved raw log and puzzle file. Step 5 was verified to reproduce `results.csv`, `statistical_tests.csv`, `qualitative_analysis.md`, and the three result figures byte-identically.

Before a live run, copy `.env.example` to `.env` and set `LLM_API_BASE`, `LLM_MODEL`, and either `LLM_API_KEY` or `LLM_API_KEY_FILE` (a one-line file containing the key; `~` is expanded). The endpoint hostname changes each time a tunnel restarts; a stale URL yields 502/503 errors or timeouts and the runner aborts on two failed `/health` checks.

---

## 10. Data and artifacts

| Artifact | Contents |
|---|---|
| `data/puzzles.jsonl` | The 30 puzzles: id, question, four options, ground truth, decoy, and for both regimes the two evidence cards. Generated deterministically by `scripts/build_puzzles.py`. |
| `prompts/` | Six system prompts: `solo.txt`, `oracle.txt`, `p1_debate.txt`, `p2_confidence.txt`, `p3_facts.txt`, `p3_synthesis.txt`. |
| `results/raw/run_20261223T113219Z.jsonl` | The 360 raw task records of the final run: per-task answers, every debate message, confidences, extracted facts, merged fact tables, synthesis reasoning, token usage, attempts, latency, and errors. |
| `results/raw/run_20261223T113219Z.meta.json` | Run configuration: model parameters, retry policy, task plan, counts, wall time, dataset summary. |
| `results/results.csv` | The main table: one row per condition with numerators, denominators, percentages, token means, call counts, and timings. |
| `results/results.json` | Full per-cell detail including Wilson intervals, per-question correctness, per-agent flips, joint-answer distributions, baselines, paired comparisons, and metric definitions. |
| `results/statistical_tests.csv` and `.json` | All 17 paired comparisons: n pairs, discordant counts, rate difference, 95% bootstrap interval, exact McNemar p. |
| `results/qualitative_analysis.md` | Failure cases with verbatim reasoning, distributions of joint answers, role-flip tables, noisy-regime summary. |
| `results/detailed_records.md` | The complete human-readable export: all 30 puzzles with questions, options, ground truth, decoy, and both regimes' cards; all 360 task records with every verbatim message, fact list, merged table, reasoning, confidence, token count, and flip classification; appendix with all six prompt templates. |
| `results/all_tasks.csv` | Flat machine-readable export: 360 rows (one per task) with scalars unpacked and the full record JSON in the last column. |
| `results/figures/design_schematic.png` | Figure 1, the design schematic (drawn by `scripts/make_schematic.py`). |
| `results/figures/joint_accuracy.png`, `flip_rates.png`, `agreement_and_tokens.png` | Figures 2–4 (drawn by `src/evaluation.py`). |
| `results/smoke/` | Smoke-test outputs on the first 2 puzzles: raw log, metadata, summary. |

---

## 11. Repository layout

```
README.md                     this document
REPORT.md                     narrative research report and interpretation
requirements.txt              Python dependencies
.env.example                  environment template (endpoint, model, key source)
.gitignore
data/puzzles.jsonl            30-puzzle benchmark with both regimes' cards
prompts/solo.txt              system prompts for the six call types
prompts/oracle.txt
prompts/p1_debate.txt
prompts/p2_confidence.txt
prompts/p3_facts.txt
prompts/p3_synthesis.txt
scripts/build_puzzles.py      deterministic benchmark builder
scripts/export_detailed_records.py   full verbatim export (Markdown + CSV)
scripts/make_schematic.py     draws the design schematic
src/model_client.py           OpenAI-compatible client, retry policy, health check
src/agents.py                 prompt loading, strict JSON schemas, validation
src/experiment.py             task plan and P1/P2/P3/oracle/solo implementations
src/evaluation.py             metrics, paired tests, figures, qualitative notes, offline rebuild CLI
src/stats.py                  Wilson CI, exact McNemar, paired bootstrap
src/main.py                   runner entry point (smoke / full / resume)
results/raw/run_20261223T113219Z.jsonl
results/raw/run_20261223T113219Z.meta.json
results/results.csv
results/results.json
results/statistical_tests.csv
results/statistical_tests.json
results/qualitative_analysis.md
results/detailed_records.md
results/all_tasks.csv
results/figures/design_schematic.png
results/figures/joint_accuracy.png
results/figures/flip_rates.png
results/figures/agreement_and_tokens.png
results/smoke/smoke_summary_20261223T112333Z.json
results/smoke/raw/run_20261223T112333Z.jsonl
results/smoke/raw/run_20261223T112333Z.meta.json
```
