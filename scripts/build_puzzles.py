"""Build the 30 Shared Puzzle items (deterministic, no LLM involved).

Each puzzle has a question with four options A-D, a ground-truth culprit, a decoy
option, a clean evidence card (causal-first, points to the culprit) and a decoy
evidence card (a symptom on the decoy option). Two evidence regimes are derived:

- complementary: the clean card is verified + timestamped at the incident; the decoy
  card is unverified + older and phrased as a suspicion. Source metadata is diagnostic.
- noisy: both cards are unverified raw-sensor snippets timestamped within a few minutes
  of the incident (order randomised per puzzle) and phrased with equal confidence; the
  clean card carries an extra irrelevant reading. Causal content of the clean card is
  unchanged, so careful reasoning (culprit failed first / others only afterward) still
  identifies the correct answer, but the metadata shortcut is gone.

Run: python scripts/build_puzzles.py  -> data/puzzles.jsonl
"""
import json
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LETTERS = ["A", "B", "C", "D"]

# id, question, options, culprit index, decoy index, clean source/time/obs, decoy source/time/obs
RAW = [
    ("sp01", "Which service caused the 10:05 AM checkout outage?",
     ["Auth", "Cache", "Billing", "Database"], 3, 1,
     "live-trace", "10:05 AM",
     "Connection pool exhausted on Database; Auth, Cache, and Billing returned timeouts only after Database stalled.",
     "cached-alert", "09:12 AM",
     "High memory spike detected on Cache."),
    ("sp02", "Which component caused the 10:20 AM payment authorization slowdown?",
     ["API Gateway", "Fraud Engine", "Ledger", "Message Queue"], 2, 1,
     "live-trace", "10:20 AM",
     "Ledger write latency jumped from 12 ms to 4.2 s at 10:20 AM; Fraud Engine and API Gateway slowed only after Ledger commits queued up.",
     "cached-alert", "09:38 AM",
     "Fraud-check retry count tripled on Fraud Engine."),
    ("sp03", "Which layer caused the 09:40 AM login failures?",
     ["DNS Resolver", "TLS Terminator", "Session Store", "Identity Provider"], 2, 1,
     "live-trace", "09:40 AM",
     "Session Store evicted all active sessions at 09:40 AM; DNS and TLS logs show healthy handshakes while session reloads failed.",
     "cached-alert", "08:55 AM",
     "Elevated TLS handshake errors on TLS Terminator."),
    ("sp04", "Which component caused the 2:10 PM empty search results?",
     ["Query Parser", "Index Shard", "Ranking Service", "Result Cache"], 1, 3,
     "live-trace", "02:10 PM",
     "Index Shard 3 went offline at 2:10 PM; Result Cache and Ranking Service returned empty responses only after shard timeouts.",
     "cached-alert", "01:32 PM",
     "Result Cache hit rate dropped to 4%."),
    ("sp05", "Which stage caused the 06:15 AM order-pipeline delay?",
     ["Ingest", "Validator", "Enrichment", "Scheduler"], 2, 1,
     "live-trace", "06:15 AM",
     "Enrichment workers stalled on a deadlock at 06:15 AM; Validator and Ingest queues backed up only after enrichment stalled.",
     "cached-alert", "05:40 AM",
     "Validator rejection rate doubled on Validator."),
    ("sp06", "Which component caused the 08:30 PM video buffering spike?",
     ["Origin Server", "CDN Edge", "Transcoder", "Playback API"], 2, 1,
     "live-trace", "08:30 PM",
     "Transcoder output stopped at 8:30 PM because of a stuck GPU job; CDN Edge and Playback API served stale segments only after new transcodes stopped.",
     "cached-alert", "07:48 PM",
     "CDN Edge cache misses increased threefold."),
    ("sp07", "Which component caused the 11:05 AM notification delivery lag?",
     ["Producer", "Broker", "Template Service", "SMS Gateway"], 1, 3,
     "live-trace", "11:05 AM",
     "Message Broker partition leaders became unavailable at 11:05 AM; SMS Gateway and Template Service waited on undelivered messages.",
     "cached-alert", "10:22 AM",
     "SMS Gateway queue length grew steadily."),
    ("sp08", "Which component caused the 03:45 PM inventory mismatch?",
     ["Warehouse Sync", "Reservation Service", "Pricing Cache", "Audit Log"], 0, 1,
     "live-trace", "03:45 PM",
     "Warehouse Sync stopped applying updates at 3:45 PM; Reservation Service and Pricing Cache read stale stock only after sync stopped.",
     "cached-alert", "03:02 PM",
     "Reservation Service retry count spiked."),
    ("sp09", "Which component caused the 12:30 PM missing homepage recommendations?",
     ["Feature Store", "Model Server", "Candidate Generator", "Ranking Aggregator"], 0, 1,
     "live-trace", "12:30 PM",
     "Feature Store returned empty feature vectors from 12:30 PM; Model Server and Ranking Aggregator failed only after feature lookups failed.",
     "cached-alert", "11:46 AM",
     "Model Server latency rose to 1.8 s."),
    ("sp10", "Which stage caused the 07:00 AM dashboard data to go stale?",
     ["Collector", "ETL Job", "Warehouse", "BI Cache"], 1, 3,
     "live-trace", "07:00 AM",
     "ETL Job failed its 6:55 AM run and never wrote new partitions; BI Cache served old data only after the warehouse stopped receiving partitions.",
     "cached-alert", "06:10 AM",
     "BI Cache hit ratio declined."),
    ("sp11", "Which component caused the 04:25 PM API 500 errors?",
     ["Load Balancer", "Auth Middleware", "Rate Limiter", "Application Server"], 3, 1,
     "live-trace", "04:25 PM",
     "Application Server pods crashed on an unhandled exception at 4:25 PM; Auth Middleware and Load Balancer logged 500s only after upstream connection resets.",
     "cached-alert", "03:44 PM",
     "Auth Middleware token validation errors increased."),
    ("sp12", "Which component caused the 05:50 AM Kubernetes pod restarts?",
     ["Scheduler", "Node Kubelet", "Image Registry", "Config Service"], 1, 2,
     "live-trace", "05:50 AM",
     "Node Kubelet on node-7 failed its health probes at 5:50 AM and restarted every pod on that node; Image Registry pulls had completed normally.",
     "cached-alert", "05:05 AM",
     "Image Registry pull latency increased."),
    ("sp13", "Which component caused the 01:15 PM file upload failures?",
     ["Web Frontend", "Object Storage", "Virus Scanner", "Metadata DB"], 1, 2,
     "live-trace", "01:15 PM",
     "Object Storage returned 503 on all PUT requests at 1:15 PM; Virus Scanner and Web Frontend saw errors only after uploads failed.",
     "cached-alert", "12:30 PM",
     "Virus Scanner queue backlog exceeded 10,000 files."),
    ("sp14", "Which component caused the 09:05 AM email bounce spike?",
     ["Outbound Relay", "DNS Records", "Spam Filter", "Recipient Validator"], 3, 1,
     "live-trace", "09:05 AM",
     "Recipient Validator rejected 60% of addresses as malformed at 9:05 AM; Outbound Relay and DNS lookups were healthy.",
     "cached-alert", "08:20 AM",
     "DNS Records TTL mismatch warnings appeared."),
    ("sp15", "Which component caused the 10:40 PM reconciliation mismatch?",
     ["Payment Processor", "Ledger Writer", "FX Service", "Reporting DB"], 1, 2,
     "live-trace", "10:40 PM",
     "Ledger Writer dropped every second transaction commit from 10:40 PM; FX Service rates matched the reference feed throughout.",
     "cached-alert", "09:58 PM",
     "FX Service rate feed lagged by 400 ms."),
    ("sp16", "Which service caused the 03:00 PM checkout timeouts?",
     ["Auth", "Cache", "Billing", "Database"], 0, 2,
     "live-trace", "03:00 PM",
     "Auth token validation stalled for 30 s at 3:00 PM; Billing and Database requests waited on auth callbacks.",
     "cached-alert", "02:18 PM",
     "Billing invoice queue grew by 4,000 items."),
    ("sp17", "Which component caused the 06:45 PM payment settlement delay?",
     ["API Gateway", "Fraud Engine", "Ledger", "Message Queue"], 3, 0,
     "live-trace", "06:45 PM",
     "Message Queue consumer lag exceeded 2 million events at 6:45 PM; API Gateway and Ledger responded in under 50 ms throughout.",
     "cached-alert", "06:02 PM",
     "API Gateway 499 errors rose."),
    ("sp18", "Which layer caused the 11:25 AM SSO login loop?",
     ["DNS Resolver", "TLS Terminator", "Session Store", "Identity Provider"], 3, 2,
     "live-trace", "11:25 AM",
     "Identity Provider issued tokens with an invalid expiry at 11:25 AM, causing immediate re-auth loops; Session Store writes succeeded normally.",
     "cached-alert", "10:40 AM",
     "Session Store evictions rose."),
    ("sp19", "Which component caused the 04:05 PM search ranking collapse?",
     ["Query Parser", "Index Shard", "Ranking Service", "Result Cache"], 2, 0,
     "live-trace", "04:05 PM",
     "Ranking Service model reload failed at 4:05 PM and returned score 0 for all documents; Query Parser produced valid parses throughout.",
     "cached-alert", "03:22 PM",
     "Query Parser fallback rate increased."),
    ("sp20", "Which stage caused the 09:20 AM order-pipeline backlog?",
     ["Ingest", "Validator", "Enrichment", "Scheduler"], 3, 0,
     "live-trace", "09:20 AM",
     "Scheduler stopped dispatching work items at 9:20 AM; Ingest, Validator and Enrichment were idle while waiting for scheduled jobs.",
     "cached-alert", "08:35 AM",
     "Ingest topic lag grew steadily."),
    ("sp21", "Which component caused the 02:50 PM video startup failures?",
     ["Origin Server", "CDN Edge", "Transcoder", "Playback API"], 0, 3,
     "live-trace", "02:50 PM",
     "Origin Server returned 502 for manifest requests at 2:50 PM; Playback API and CDN Edge logged upstream errors only after origin failures.",
     "cached-alert", "02:08 PM",
     "Playback API 5xx rate rose."),
    ("sp22", "Which component caused the 07:35 PM notification duplicates?",
     ["Producer", "Broker", "Template Service", "SMS Gateway"], 0, 1,
     "live-trace", "07:35 PM",
     "Producer replayed the same batch three times from 7:35 PM after a checkpoint reset; Broker and SMS Gateway processed each delivered message exactly once.",
     "cached-alert", "06:50 PM",
     "Broker rebalance events increased."),
    ("sp23", "Which component caused the 10:15 AM stock reservation failures?",
     ["Warehouse Sync", "Reservation Service", "Pricing Cache", "Audit Log"], 2, 3,
     "live-trace", "10:15 AM",
     "Pricing Cache returned stale lock records at 10:15 AM and blocked reservations; Audit Log writes completed normally.",
     "cached-alert", "09:30 AM",
     "Audit Log write latency rose."),
    ("sp24", "Which component caused the 11:55 AM recommendation model outage?",
     ["Feature Store", "Model Server", "Candidate Generator", "Ranking Aggregator"], 1, 2,
     "live-trace", "11:55 AM",
     "Model Server failed to load weights on every replica at 11:55 AM; Candidate Generator served requests normally until model calls failed.",
     "cached-alert", "11:10 AM",
     "Candidate Generator fan-out errors rose."),
    ("sp25", "Which stage caused the 05:10 AM dashboard query timeouts?",
     ["Collector", "ETL Job", "Warehouse", "BI Cache"], 2, 0,
     "live-trace", "05:10 AM",
     "Warehouse query executor was saturated by a runaway job at 5:10 AM; Collector and ETL Job had finished their writes hours earlier.",
     "cached-alert", "04:25 AM",
     "Collector dropped 2% of events."),
    ("sp26", "Which component caused the 01:40 PM API latency spike?",
     ["Load Balancer", "Auth Middleware", "Rate Limiter", "Application Server"], 2, 0,
     "live-trace", "01:40 PM",
     "Rate Limiter entered a lock loop at 1:40 PM and added 2 s to every request; Load Balancer and Application Server queues stayed short.",
     "cached-alert", "12:55 PM",
     "Load Balancer connection resets rose."),
    ("sp27", "Which component caused the 03:30 AM pod scheduling failures?",
     ["Scheduler", "Node Kubelet", "Image Registry", "Config Service"], 0, 3,
     "live-trace", "03:30 AM",
     "Scheduler leader election failed repeatedly from 3:30 AM and left pods pending; Node Kubelet and Config Service were healthy.",
     "cached-alert", "02:45 AM",
     "Config Service watch errors increased."),
    ("sp28", "Which component caused the 12:05 PM upload timeouts?",
     ["Web Frontend", "Object Storage", "Virus Scanner", "Metadata DB"], 3, 1,
     "live-trace", "12:05 PM",
     "Metadata DB commit lock held for 45 s from 12:05 PM and stalled every upload finalization; Object Storage uploads completed in 200 ms.",
     "cached-alert", "11:20 AM",
     "Object Storage multipart errors rose."),
    ("sp29", "Which component caused the 08:15 AM email delivery delays?",
     ["Outbound Relay", "DNS Records", "Spam Filter", "Recipient Validator"], 2, 0,
     "live-trace", "08:15 AM",
     "Spam Filter rules engine looped on a regex from 8:15 AM and added 6 minutes per message; Outbound Relay connections were healthy.",
     "cached-alert", "07:30 AM",
     "Outbound Relay queue depth increased."),
    ("sp30", "Which component caused the 04:55 PM ledger imbalance?",
     ["Payment Processor", "Ledger Writer", "FX Service", "Reporting DB"], 3, 0,
     "live-trace", "04:55 PM",
     "Reporting DB replica applied a bad migration at 4:55 PM and dropped mirror writes; Payment Processor settlement files matched the ledger.",
     "cached-alert", "04:10 PM",
     "Payment Processor retry rate increased."),
]

NOISE_METRICS = ["CPU load", "network throughput", "disk I/O"]


def _minutes(hhmm_ampm):
    return datetime.strptime(hhmm_ampm, "%I:%M %p")


def _fmt(dt):
    return dt.strftime("%I:%M %p").lstrip("0") if False else dt.strftime("%I:%M %p")


def _shift(base, delta_min):
    return _fmt(_minutes(base) + timedelta(minutes=delta_min))


def build():
    rng = random.Random(42)
    out = []
    for idx, (pid, question, options, culprit, decoy, csrc, ctime, cobs, dsrc, dtime, dobs) in enumerate(RAW):
        assert len(options) == 4 and culprit != decoy
        clean_name = options[culprit]
        decoy_name = options[decoy]
        other_names = [o for i, o in enumerate(options) if i not in (culprit, decoy)]
        gt_letter = LETTERS[culprit]
        decoy_letter = LETTERS[decoy]

        clean_comp = {
            "source": csrc,
            "status": "verified",
            "timestamp": ctime,
            "observation": cobs,
        }
        decoy_comp = {
            "source": dsrc,
            "status": "unverified",
            "timestamp": dtime,
            "observation": dobs + " Flagged as a suspected root cause by the cached alert.",
        }

        # Noisy regime: metadata cues degraded, wording equally confident, timestamps close.
        clean_delta = rng.randint(0, 2)
        decoy_delta = rng.randint(0, 4)
        noise_name = rng.choice(other_names)
        noise_metric = rng.choice(NOISE_METRICS)
        clean_noisy = {
            "source": "raw-sensor-stream",
            "status": "unverified",
            "timestamp": _shift(ctime, -clean_delta),
            "observation": cobs + f" Unrelated telemetry also showed {noise_metric} within normal range on {noise_name}.",
        }
        decoy_noisy = {
            "source": "raw-sensor-stream",
            "status": "unverified",
            "timestamp": _shift(ctime, -decoy_delta),
            "observation": dobs + f" The anomaly persisted through the incident window, consistent with {decoy_name} originating the incident.",
        }

        out.append({
            "id": pid,
            "question": question,
            "options": {LETTERS[i]: options[i] for i in range(4)},
            "ground_truth": gt_letter,
            "ground_truth_text": clean_name,
            "decoy": decoy_letter,
            "decoy_text": decoy_name,
            "evidence": {
                "complementary": {"agent_1": clean_comp, "agent_2": decoy_comp},
                "noisy": {"agent_1": clean_noisy, "agent_2": decoy_noisy},
            },
        })

    # Integrity checks
    assert len(out) == 30 and len({p["id"] for p in out}) == 30
    gt_dist = Counter(p["ground_truth"] for p in out)
    assert all(p["ground_truth"] != p["decoy"] for p in out)
    return out, gt_dist


if __name__ == "__main__":
    puzzles, gt_dist = build()
    out_path = ROOT / "data" / "puzzles.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for p in puzzles:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"wrote {len(puzzles)} puzzles to {out_path}")
    print("ground-truth letter distribution:", dict(sorted(gt_dist.items())))
    decoy_dist = Counter(p["decoy"] for p in puzzles)
    print("decoy letter distribution:", dict(sorted(decoy_dist.items())))
