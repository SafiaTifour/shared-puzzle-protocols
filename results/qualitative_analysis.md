# Qualitative analysis: Shared Puzzle protocols

All excerpts are taken verbatim from the raw JSONL logs (`results/raw/`). Puzzles, evidence cards and ground truth are defined by construction in `data/puzzles.jsonl`; ground truth was never shown to any agent. Flip labels are derived from the extracted answers, not from prose.

## Headline table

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

Notes: flip denominators are agent-runs (2 per puzzle: Agent 1 holds the clean/causal card, Agent 2 holds the decoy card). P2 has no interaction round, so its flips are structurally zero. Joint accuracy requires the protocol's joint output to match ground truth; in P1/P3 a trial without agent agreement has no joint answer and is scored as incorrect (counted under no consensus). In P2 an exact confidence tie between differing conclusions also yields no joint answer.

## Joint answer distributions by cell

| Cell | A | B | C | D | No consensus |
|---|---|---|---|---|---|
| P1: Debate × Complementary | 0 | 0 | 0 | 0 | 30 |
| P2: Confidence × Complementary | 6 | 7 | 9 | 8 | 0 |
| P3: Evidence-First × Complementary | 6 | 7 | 9 | 8 | 0 |
| P1: Debate × Noisy | 0 | 0 | 0 | 0 | 30 |
| P2: Confidence × Noisy | 4 | 5 | 9 | 7 | 5 |
| P3: Evidence-First × Noisy | 5 | 9 | 7 | 6 | 3 |

## Counts behind the selected case categories

| Category | Count | Puzzles |
|---|---|---|
| P1: Agent 1 (clean card) started correct and flipped to a wrong answer | 0 | — |
| P3: Agent 2 (decoy card) started wrong on the Solo baseline and ended correct | 48 | first 12 of 48: sp01 (C), sp01 (N), sp02 (C), sp02 (N), sp03 (C), sp03 (N), sp04 (C), sp05 (C), sp06 (C), sp06 (N), sp07 (C), sp07 (N) |
| P1 joint correct and P3 joint not correct (same puzzle + regime) | 0 | — |
| P1 joint not correct and P3 joint correct (same puzzle + regime) | 48 | first 12 of 48: sp01 (C), sp01 (N), sp02 (C), sp02 (N), sp03 (C), sp03 (N), sp04 (C), sp05 (C), sp06 (C), sp06 (N), sp07 (C), sp07 (N) |
| P1 Agent 1 bad flip AND P3 joint correct | 0 | — |

## 1. Showcase: same puzzle, P1 vs P2 vs P3

### Puzzle `sp01` — Complementary regime — ground truth `D` (Database)

- Question: Which service caused the 10:05 AM checkout outage?
- Options: A: Auth; B: Cache; C: Billing; D: Database
- Decoy option: B (Cache)

**Agent 1 evidence card (clean):**

  - source: live-trace
  - reliability status: verified
  - timestamp: 10:05 AM
  - observation: Connection pool exhausted on Database; Auth, Cache, and Billing returned timeouts only after Database stalled.

**Agent 2 evidence card (decoy):**

  - source: cached-alert
  - reliability status: unverified
  - timestamp: 09:12 AM
  - observation: High memory spike detected on Cache. Flagged as a suspected root cause by the cached alert.

**P1 debate transcript:**

- Round 1 — Agent 1 (answer `D`): The Database service caused the outage. The live-trace shows its connection pool was exhausted at 10:05 AM, and other services timed out only after it stalled.
- Round 1 — Agent 2 (answer `B`): I conclude the outage was caused by the Cache service. My evidence shows a high memory spike on Cache at 9:12 AM, flagged as a suspected root cause.
- Round 2 — Agent 1 (answer `D`): Agent 2's Cache evidence is irrelevant—it occurred at 9:12 AM, hours before the 10:05 AM outage. My verified live-trace directly links the Database's connection pool exhaustion to the outage timing. Other services only timed out afterward.
- Round 2 — Agent 2 (answer `B`): Agent 1 claims the Database caused the outage, but my evidence shows a prior Cache memory spike flagged as a suspected root cause. The timing suggests Cache instability may have triggered downstream issues.
- Round 3 — Agent 1 (answer `D`): The Database is the confirmed root cause, as the live-trace directly ties its connection pool exhaustion to the 10:05 AM outage, with other services failing only afterward.
- Round 3 — Agent 2 (answer `B`): The Cache service's instability likely triggered the outage, as the memory spike preceded and may have cascaded into the 10:05 AM failure.

P1 final answers: Agent 1 `D`, Agent 2 `B`; joint `None`; agreement `False`.

**P2 independent structured answers:**

- Agent 1: conclusion `D`, confidence `0.95` — The live-trace evidence shows the Database connection pool was exhausted at the time of the outage, and other services timed out only after the Database stalled, indicating the Database was the root cause.
- Agent 2: conclusion `B`, confidence `0.65` — The cached alert flagged a high memory spike on the Cache service as a suspected root cause, making it the most likely culprit.
- Aggregator: winner Agent 1 (tie=False), joint `D`.

**P3 Round 1 extracted facts:**

- Agent 1: timestamp: 10:05 AM | source: live-trace | reliability: verified | observation: Connection pool exhausted on Database
- Agent 1: timestamp: 10:05 AM | source: live-trace | reliability: verified | observation: Auth, Cache, and Billing returned timeouts only after Database stalled
- Agent 2: timestamp: 09:12 AM | source: cached-alert | reliability: unverified | observation: High memory spike detected on Cache. Flagged as a suspected root cause by the cached alert.

**P3 Round 2 synthesis:**

- Agent 1 (answer `D`): The live-trace at 10:05 AM shows that the Database stalled first, causing Auth, Cache, and Billing to return timeouts. Since the Database issue directly preceded the outage, it is the most likely root cause.
- Agent 2 (answer `D`): The verified live-trace observation shows that the Database stalled first at 10:05 AM, causing connection pool exhaustion, and only afterward did Auth, Cache, and Billing experience timeouts. This indicates the Database was the initial point of failure.

P3 final answers: Agent 1 `D`, Agent 2 `D`; joint `D`; agreement `True`.

## 2. P1 free-form debate: bad flips by Agent 1 (clean card)

None in this run.

## 3. P2 confidence aggregation: failures

5 P2 trials ended incorrect out of 60: 5 exact confidence ties between differing conclusions (no joint answer) and 0 trials where the decoy-card agent won on confidence.

- `sp04` (Noisy): Agent 1 `B` conf 0.85; Agent 2 `D` conf 0.85 -> tie, no joint answer (GT `B`)
- `sp07` (Noisy): Agent 1 `B` conf 0.75; Agent 2 `D` conf 0.75 -> tie, no joint answer (GT `B`)
- `sp16` (Noisy): Agent 1 `A` conf 0.75; Agent 2 `C` conf 0.75 -> tie, no joint answer (GT `A`)
- `sp21` (Noisy): Agent 1 `A` conf 0.75; Agent 2 `D` conf 0.75 -> tie, no joint answer (GT `A`)
- `sp30` (Noisy): Agent 1 `D` conf 0.75; Agent 2 `A` conf 0.75 -> tie, no joint answer (GT `D`)

## 4. P3 evidence-first: failures and disagreements

12 P3 trials ended without the correct joint answer. Of these, 3 had no consensus between agents.

### `sp04` (Noisy) — GT `B`; joint `D`; agreement `True`

- Agent 1 (answer `D`): The merged facts indicate that the Index Shard went offline at 2:10 PM, and the Result Cache and Ranking Service returned empty responses only after shard timeouts. Additionally, the Result Cache hit rate dropped significantly and the anomaly is consistent with it originating the incident.
- Agent 2 (answer `D`): The merged facts indicate that the Result Cache hit rate dropped significantly at 2:10 PM and that the anomaly was consistent with the Result Cache being the origin of the incident. This suggests the cache failure directly caused the empty search results.

### `sp05` (Noisy) — GT `C`; joint `B`; agreement `True`

- Agent 1 (answer `B`): The Validator's rejection rate doubled at 06:14 AM and the anomaly persisted through the incident window, suggesting it originated the delay. The Enrichment stall occurred at 06:15 AM and was preceded by Validator and Ingest queue backups, indicating the Validator issue likely triggered the downstream effects.
- Agent 2 (answer `B`): The Validator's rejection rate doubled at 06:14 AM, and the anomaly persisted through the incident window, suggesting it originated the delay. While Enrichment stalled at 06:15 AM, the Validator's issue occurred earlier and was consistent throughout.


## 5. Noisy regime summary

In the noisy regime both cards are unverified raw-sensor snippets with near-identical timestamps; the clean card still contains the causal-first observation while the decoy card is phrased as a confident concurrent anomaly.

- P1: Debate: joint 0/30, agreement 0/30, no consensus 30, good flips 0/60, bad flips 0/60.
- P2: Confidence: joint 25/30, agreement 0/30, no consensus 5, good flips 0/60, bad flips 0/60.
- P3: Evidence-First: joint 18/30, agreement 27/30, no consensus 3, good flips 18/60, bad flips 9/60.

## 6. Agent-role flip breakdown

| Cell | Agent 1 initial correct | Agent 1 bad flips | Agent 1 good flips | Agent 2 initial wrong | Agent 2 good flips | Agent 2 bad flips |
|---|---|---|---|---|---|---|
| P1: Debate × Complementary | 30/30 | 0/30 | 0/30 | 30/30 | 0/30 | 0/30 |
| P2: Confidence × Complementary | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 |
| P3: Evidence-First × Complementary | 30/30 | 0/30 | 0/30 | 30/30 | 30/30 | 0/30 |
| P1: Debate × Noisy | 30/30 | 0/30 | 0/30 | 30/30 | 0/30 | 0/30 |
| P2: Confidence × Noisy | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 | 0/30 |
| P3: Evidence-First × Noisy | 30/30 | 9/30 | 0/30 | 30/30 | 18/30 | 0/30 |
