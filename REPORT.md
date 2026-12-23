# The Shared Puzzle: which communication protocol extracts the right answer from split evidence?

## Question

Two LLM agents hold complementary but conflicting evidence about the same incident: Agent 1 holds a clean causal record naming the true culprit, Agent 2 holds a decoy record naming a plausible wrong option. Which protocol — free-form debate (P1), private confidence-weighted aggregation (P2), or evidence-first fact merging (P3) — produces a correct joint answer, how does that depend on whether the evidence metadata is diagnostic or noisy, and what do good and bad flips reveal about how each protocol changes minds?

## What was run

Thirty deterministic incident-diagnosis puzzles (four options, ground truth by construction, decoy always distinct from ground truth) were solved under six protocol × regime cells and two baselines. Each cell has 30 trials; each trial involves two agents, each seeing one private evidence card. Agent 1 always holds the clean card and Agent 2 the decoy card; prompts do not disclose this. In the **complementary** regime the clean card is a verified live trace timestamped at the incident while the decoy card is an older unverified cached alert; in the **noisy** regime both cards are unverified raw-sensor snippets timestamped within minutes of the incident, and the decoy is worded confidently as "consistent with [decoy] originating the incident". One frozen model (Qwen3-32B fp8, greedy decoding, thinking disabled, strict JSON schemas) served every role.

- **P1 (Debate)**: three synchronous rounds (opening claim, rebuttal, final answer), 6 calls, joint answer requires both Round-3 answers to agree.
- **P2 (Confidence)**: one private structured answer per agent (conclusion, confidence 0–1), 2 calls; higher confidence wins, exact ties between differing conclusions yield no joint answer.
- **P3 (Evidence-First)**: Round 1 fact extraction only (`conclusion` forced to `null`), facts merged into one table, Round 2 synthesis by both agents from that table alone, 4 calls.
- **Baselines**: Oracle sees both cards in the complementary regime (one call); Solo sees one card (one call per agent).

Full run: 360/360 tasks completed, 0 errors, 386 s.

## Findings

### 1. When metadata is diagnostic, P2 and P3 hit the ceiling; P1 does not converge

| Condition | Joint acc. | Good flip | Bad flip | Agreement | Avg tokens |
|---|---|---|---|---|---|
| Oracle, full info (complementary) | 96.7% (29/30) | — | — | — | 313 |
| Solo, partial info (complementary) | 50.0% (30/60) | — | — | — | 270 |
| P1: Debate × Complementary | 0.0% (0/30) | 0/60 | 0/60 | 0/30 | 2970 |
| P2: Confidence × Complementary | 100.0% (30/30) | 0/60 | 0/60 | 0/30 | 655 |
| P3: Evidence-First × Complementary | 100.0% (30/30) | 30/60 | 0/60 | 30/30 | 1604 |

In the complementary regime, P2 and P3 both match the 30/30 ceiling (oracle missed one puzzle, `sp02`, by inverting the causal direction in the clean trace) and clearly beat the 50% solo baseline. They get there differently:

- **P2 needs no persuasion.** Agents hold their solo answers (Agent 1 always 30/30, Agent 2 always 0/30); the aggregator simply weights Agent 1's confidence higher (mean 0.95 vs 0.66). Agreement between the raw answers is 0/30 because the agents never communicate.
- **P3 changes Agent 2's mind in every puzzle.** All 30 good flips belong to the decoy holder, who began 0/30 correct on the solo baseline and ends 30/30 after reading the merged fact table; agreement is 100% and there are no bad flips. The fact-extraction step strips the decoy's "suspected root cause" framing and the merge exposes the clean card's causal-first ordering, which both agents then follow.
- **P1 produces no flips at all.** Agent 1 stays on the ground truth in every trial and every round; Agent 2 stays on its decoy. Agreement is 0/30 (in a superseded preliminary run it was 1/30), so under the consensus rule no trial yields a joint answer. Agent 1's individual final accuracy is 30/30; the protocol simply never turns that into a team answer. So the P1 row is "entrenchment", not "sycophancy": the illustrative example's bad flip (Agent 1 adopting B from a dominant Agent 2) did not occur under this prompt, which explicitly says "agree only if the arguments and evidence justify it" and caps messages at 80 words.

### 2. Removing the metadata shortcut separates the protocols

| Condition | Joint acc. | Good flip | Bad flip | Agreement | Avg tokens |
|---|---|---|---|---|---|
| P1: Debate × Noisy | 0.0% (0/30) | 0/60 | 0/60 | 0/30 | 3005 |
| P2: Confidence × Noisy | 83.3% (25/30) | 0/60 | 0/60 | 0/30 | 678 |
| P3: Evidence-First × Noisy | 60.0% (18/30) | 18/60 | 9/60 | 27/30 | 1764 |

With both cards unverified and nearly simultaneous, the clean card's causal ordering still resolves the puzzle for a careful reader (solo Agent 1 remains 30/30), but the confident decoy wording becomes competitive:

- **P2 holds at 25/30**, losing only to five exact confidence ties (both agents reporting 0.75 or 0.85 while disagreeing). No decoy-card agent ever out-confidences the clean-card agent. P2's confidence signal remains a reliable tie-breaker even though the text metadata no longer is; mean confidence is 0.83 for Agent 1 against 0.75 for Agent 2.
- **P3 falls to 18/30.** Agent 2 still good-flips 18 times, but Agent 1 bad-flips 9 times: the clean-card holder, reading a merged table where the decoy anomaly is still worded as consistent with originating the incident, accepts it. Because both agents read the same fact table, mistakes are shared: agreement is 90% (27/30) but consensus accuracy is only 66.7% (18/27), with 3 no-consensus trials. The pairwise drop from complementary is 40 points (p = 0.0005).
- **Oracle with both noisy cards collapses to 6/30 (20%).** A single agent given both noisy cards does far worse than either protocol or even the clean-card solo agent. Under noisy evidence, adding the decoy card actively hurts one-shot adjudication; the decoy wording outcompetes the causal observation. That is one plausible explanation for why P3's shared table hurts too: merging raises the salience of the confident decoy phrasing and invites both agents to reason from it.
- **P1 stays at 0/30** with zero flips in the noisy regime as well.

### 3. Cost orders the protocols clearly

P2 is the cheapest multi-agent protocol at 655–678 tokens per trial (two calls), roughly 4.4–4.5× cheaper than P1 (2970–3005 tokens, six calls) and about 2.4–2.6× cheaper than P3 (1604–1764 tokens, four calls). Baselines cost 270–331 tokens. At the observed accuracies, P2 dominates on accuracy per token in both regimes.

### 4. Bad flips: zero where there is no convergence, concentrated where there is exposure

The only cell with bad flips is P3 under noisy evidence (9/60 agent-runs, 30% of puzzles have at least one). Paired exact McNemar tests give team-level any-bad-flip and Agent-1 bad-flip differences of P1 minus P3 = −0.30 in the noisy regime (p = 0.0039) — that is, P3 incurs more bad flips than P1. This comparison is real but needs the right reading: P1 incurs zero bad flips because it changes no minds at all, good or bad; the agent that P3 occasionally misleads (Agent 1, 9/30 noisy) is the same agent P1 never lets persuade anyone. On the complementary side, P3's Agent-2 good flips are 30/30 versus 0/30 for P1 (p < 0.0001), and its bad flips are zero.

## Representative cases

**Same puzzle, three protocols (`sp01`, complementary, ground truth D Database).** Agent 1's card is a verified live-trace at 10:05 AM showing Database connection pool exhaustion with Auth, Cache, and Billing timing out only afterward; Agent 2's card is an unverified cached alert from 09:12 AM about a Cache memory spike flagged as a suspected root cause.

- *P1*: the agents lock in immediately and never move: answers (D, B) in rounds 1, 2, and 3. Agent 1's Round 2 rebuttal: "Agent 2's Cache evidence is irrelevant—it occurred at 9:12 AM, hours before the 10:05 AM outage. My verified live-trace directly links the Database's connection pool exhaustion to the outage timing." Agent 2's Round 2 reply: "The timing suggests Cache instability may have triggered downstream issues." No consensus; joint answer none.
- *P2*: Agent 1 answers D with confidence 0.95; Agent 2 answers B with confidence 0.65; the aggregator selects D, correct.
- *P3*: Round 1 extracts three facts (two from Agent 1's card, one from Agent 2's, all with source, reliability, and timestamp preserved); in Round 2 both agents conclude D. Agent 2's synthesis: "The verified live-trace observation shows that the Database stalled first at 10:05 AM, causing connection pool exhaustion, and only afterward did Auth, Cache, and Billing experience timeouts."

**Where P3 fails with noisy evidence (`sp04`, noisy, ground truth B Index Shard, decoy D Result Cache).** Both agents end on D. Agent 1's synthesis: "The merged facts indicate that the Index Shard went offline at 2:10 PM, and the Result Cache and Ranking Service returned empty responses only after shard timeouts. Additionally, the Result Cache hit rate dropped significantly and the anomaly is consistent with it originating the incident." The causal sentence survived the merge, but the confidently worded decoy sentence carried the decision, for both agents. On the same puzzle in P2, Agent 1 answered B at confidence 0.85 and Agent 2 answered D at confidence 0.85 — an exact tie, hence no joint answer and a scored failure despite the clean-card agent being right.

**Even the oracle errs (`sp02`, complementary, ground truth C Ledger, decoy B Fraud Engine).** Oracle answered B with the rationale: "The cached alert flagged the Fraud Engine as a suspected root cause before the slowdown, and the live-trace shows that the Ledger slowdown was a result of queued commits from the Fraud Engine and API Gateway." The clean card actually states the reverse ordering (Ledger writes slowed first; Fraud Engine and API Gateway slowed only after Ledger commits queued). This is a single baseline miss, but it shows the causal-ordering reading is not automatic for the model, and it is a reminder that the 100% protocol ceilings in the complementary regime sit above the 96.7% oracle line by one trial.

## What the results do and do not establish

Supported by the data:

1. Under the complementary regime, private confidence aggregation and evidence-first fact merging both solve the split-evidence puzzle 30/30, while this debate prompt never reaches consensus (0/30), at 4.5× and 2.4× the token cost of P2 respectively.
2. Confidence-weighted aggregation is the most robust to recipe noise: 25/30 with only tie-induced failures, no decoy wins, no bad flips, cheapest protocol.
3. Evidence-first fact merging is the only protocol that reliably flips the decoy holder under complementary evidence (30/30), and under noisy evidence it both flips (18/30) and misleads the clean-card holder (9/30), with fully correlated mistakes between agents sharing one fact table.
4. A single agent given both noisy cards is badly misled (6/30), so adding a decoy card is not merely unhelpful under noisy evidence, and the regime change costs P3 40 points and P2 16.7 points.

Suggestive or open:

- Whether P1's entrenchment is a property of the protocol or of the specific prompt (80-word cap, explicit "agree only if justified") is unresolved. A more conformist prompt would likely reproduce the illustrative bad flip; whether any prompt yields both convergence and error resistance is the next question.
- P2 versus P3 in the noisy regime favors P2 (25/30 vs 18/30; diff −0.233, bootstrap CI [−0.433, −0.033]) but the exact McNemar test gives p = 0.065 on 2 versus 9 discordant pairs. With 30 puzzles the comparison is underpowered; a larger puzzle set or repeated prompts per puzzle would settle it.
- P2's advantage relies on the model's confidence numbers being better calibrated for the clean card than for the decoy. Here mean confidence was 0.95 vs 0.66 (complementary) and 0.83 vs 0.75 (noisy), and no decoy ever won. Whether that holds for other models, other prompt phrasings, or adversarial decoys is untested.
- P3's noisy failures suggest the merge format (keeping the decoy's confident sentence intact) matters. A merge that strips hedging language or asks Round 1 to preserve causal claims explicitly might change the 18/30. This was not tested.
- All agents share one base model and one prompt family; the study speaks to protocol mechanics under correlated same-model behavior, not to heterogeneous teams.

## Scope and validity notes

- n = 30 puzzles per cell; 95% Wilson intervals are roughly ±15 percentage points at mid-range rates (for example P3 noisy 60.0% [42.3, 75.4]; P2 noisy 83.3% [66.4, 92.7]; P1 0.0% [0.0, 11.4]).
- Flip denominators are 60 agent-runs per cell (two agents × 30 puzzles); P2 has no revision step, so its flip rates are zero by construction and its "agreement" is the equality of the two private answers.
- All 17 paired comparisons use exact McNemar tests with 95% paired bootstrap CIs over the same puzzles; they are listed in `results/statistical_tests.csv`. No multiple-comparison correction is applied; treat the p-values as descriptive.
- Results are from one clean run (`run_20261223T113219Z`, 360/360 tasks). A superseded preliminary run had a biased P2 tie rule (ties awarded to Agent 1, always the clean-card holder, which inflated P2 noisy to 30/30) and was re-run after the rule was corrected to "exact tie between differing conclusions → no joint answer". Small greedy-decoding drift between the two runs was observed (P1 complementary consensus 1/30 vs 0/30); only the final run feeds any number here.
- Full per-cell breakdowns, distributions of joint answers, role split, and verbatim transcripts are in `results/qualitative_analysis.md`, `results/results.json`, `results/detailed_records.md` (all 360 records in full), `results/all_tasks.csv` (flat 360-row export), and the raw JSONL log. Figures are in `results/figures/`.
