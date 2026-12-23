"""Draw the design schematic used in the README (static PNG, no data needed)."""
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "figures" / "design_schematic.png"

C = {
    "ink": "#1F2A24",
    "muted": "#4A554F",
    "clean": "#2F6B4F",
    "clean_bg": "#E6F1EB",
    "decoy": "#B8434A",
    "decoy_bg": "#FAE9EA",
    "comp": "#2F6B4F",
    "comp_bg": "#E6F1EB",
    "noisy": "#6F5FA8",
    "noisy_bg": "#EDE9F7",
    "p1": "#3E68A8",
    "p1_bg": "#E7EEF8",
    "p2": "#C46A2E",
    "p2_bg": "#FBEEE2",
    "p3": "#3F8F57",
    "p3_bg": "#E6F4EA",
    "card": "#FFFFFF",
}


def box(ax, x0, y0, x1, y1, fc, ec, lw=1.2, ls="-", r=1.0, z=2):
    p = FancyBboxPatch((x0, y0), x1 - x0, y1 - y0,
                       boxstyle=f"round,pad=0,rounding_size={r}",
                       facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls, zorder=z)
    ax.add_patch(p)
    return p


def arrow(ax, x0, y0, x1, y1, color="#44504A", lw=1.4, style="-|>"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style, mutation_scale=11,
                                 linewidth=lw, color=color, zorder=5, shrinkA=0, shrinkB=0))


def build():
    fig, ax = plt.subplots(figsize=(13.2, 7.4))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # ---------- 1. puzzle + cards ----------
    ax.text(2, 97.2, "1  One shared puzzle (30 items)", fontsize=10.5, fontweight="bold", color=C["ink"], va="top")

    box(ax, 2, 74.5, 46, 94, C["card"], "#8C9A93", lw=1.1)
    ax.text(4, 92.0, "Question sp01 (example)", fontsize=8.6, fontweight="bold", color=C["muted"], va="top")
    ax.text(4, 89.0, "\"Which service caused the 10:05 AM checkout outage?\"", fontsize=8.8, color=C["ink"], va="top", style="italic")
    ax.text(4, 84.8, "Options:  A: Auth    B: Cache    C: Billing    D: Database", fontsize=8.8, color=C["ink"], va="top")
    ax.text(4, 80.4, "Ground truth D and decoy B are stored in the data file for scoring", fontsize=8.2, color=C["muted"], va="top")
    ax.text(4, 77.2, "only. Neither is ever included in any prompt.", fontsize=8.2, color=C["muted"], va="top")

    # Agent 1 card
    box(ax, 48.5, 74.5, 72.5, 94, C["clean_bg"], C["clean"], lw=1.4)
    ax.text(50.5, 92.0, "Agent 1 card: clean, causal", fontsize=8.8, fontweight="bold", color=C["clean"], va="top")
    ax.text(50.5, 88.6, "verified live-trace, 10:05 AM", fontsize=8.2, color=C["ink"], va="top")
    ax.text(50.5, 84.2, "\"Connection pool exhausted on\nDatabase; Auth, Cache, and Billing\nreturned timeouts only after\nDatabase stalled.\"", fontsize=8.0, color=C["ink"], va="top", linespacing=1.25)

    # Agent 2 card
    box(ax, 74.5, 74.5, 98.5, 94, C["decoy_bg"], C["decoy"], lw=1.4)
    ax.text(76.5, 92.0, "Agent 2 card: decoy", fontsize=8.8, fontweight="bold", color=C["decoy"], va="top")
    ax.text(76.5, 88.6, "unverified cached-alert, 09:12 AM", fontsize=8.2, color=C["ink"], va="top")
    ax.text(76.5, 84.2, "\"High memory spike detected on\nCache. Flagged as a suspected\nroot cause by the cached alert.\"", fontsize=8.0, color=C["ink"], va="top", linespacing=1.25)

    ax.text(50, 72.0, "Each agent sees the question, the four options, and only its own private card. Card assignment is fixed (Agent 1 clean, Agent 2 decoy) and never revealed.",
            fontsize=8.0, color=C["muted"], ha="center", va="top")

    # ---------- 2. regimes ----------
    ax.text(2, 68.2, "2  Evidence regime (same puzzle, two versions)", fontsize=10.5, fontweight="bold", color=C["ink"], va="top")

    box(ax, 2, 57.5, 49, 66, C["comp_bg"], C["comp"], lw=1.3)
    ax.text(4, 64.6, "Complementary", fontsize=9.2, fontweight="bold", color=C["comp"], va="top")
    ax.text(4, 61.4, "Clean card: verified, timestamped at the incident.  Decoy card: unverified, older,", fontsize=7.9, color=C["ink"], va="top")
    ax.text(4, 58.9, "\"suspected root cause\".  Source metadata is diagnostic.", fontsize=7.9, color=C["ink"], va="top")

    box(ax, 51, 57.5, 98, 66, C["noisy_bg"], C["noisy"], lw=1.3)
    ax.text(53, 64.6, "Noisy", fontsize=9.2, fontweight="bold", color=C["noisy"], va="top")
    ax.text(53, 61.4, "Both cards: raw-sensor-stream, unverified, timestamps within minutes of the incident.", fontsize=7.9, color=C["ink"], va="top")
    ax.text(53, 58.9, "Decoy worded confidently (\"consistent with ... originating the incident\"); metadata shortcut removed.", fontsize=7.9, color=C["ink"], va="top")

    # ---------- 3. protocols ----------
    ax.text(2, 54.4, "3  Communication protocol (three arms, each run under both regimes)", fontsize=10.5, fontweight="bold", color=C["ink"], va="top")

    cols = [
        ("P1: Free-form debate", C["p1"], C["p1_bg"],
         ["Round 1: opening claim (2 calls)",
          "Round 2: rebuttal (2 calls)",
          "Round 3: final answer (2 calls)"],
         ["Each round reads the prior transcript;",
          "messages capped at 80 words;",
          "\"agree only if the evidence justifies it\".",
          "",
          "Joint answer = both Round-3 answers agree;",
          "disagreement yields no joint answer.",
          "6 calls per trial."]),
        ("P2: Confidence aggregation", C["p2"], C["p2_bg"],
         ["Agent 1: private one-shot answer",
          "(conclusion + confidence 0-1, 1 call)",
          "Agent 2: private one-shot answer",
          "(conclusion + confidence 0-1, 1 call)"],
         ["No communication between agents.",
          "",
          "Deterministic script: higher confidence wins;",
          "exact tie between differing conclusions",
          "yields no joint answer.",
          "2 calls per trial."]),
        ("P3: Evidence-first adjudication", C["p3"], C["p3_bg"],
         ["Round 1: facts only (2 calls)",
          "structured timestamp/source/reliability/observation;",
          "conclusion field forced null",
          "Merged fact table shared with both agents",
          "Round 2: synthesis (2 calls)"],
         ["Round-2 inputs are the merged facts only,",
          "not the raw cards.",
          "",
          "Joint answer = both final answers agree;",
          "disagreement yields no joint answer.",
          "4 calls per trial."]),
    ]
    x_ranges = [(2, 33), (34.5, 65.5), (67, 98)]
    for (title, col, bg, steps, notes), (x0, x1) in zip(cols, x_ranges):
        box(ax, x0, 9.2, x1, 52.4, C["card"], col, lw=1.5, r=1.2)
        box(ax, x0, 47.6, x1, 52.4, col, col, lw=0)
        cx = (x0 + x1) / 2
        ax.text(cx, 50.0, title, fontsize=9.3, fontweight="bold", color="#FFFFFF", ha="center", va="center")
        y = 45.6
        for i, s in enumerate(steps):
            if s == "":
                y -= 2.0
                continue
            ax.text(x0 + 1.5, y, s, fontsize=7.5, color=C["ink"], va="top", linespacing=1.15,
                    fontweight="bold" if i == 0 else "normal")
            y -= 2.7 if i == 0 else 2.5
        # notes block at bottom of each column
        box(ax, x0 + 1.2, 12.0, x1 - 1.2, 30.5, bg, col, lw=0.9, r=0.8)
        yy = 29.0
        for s in notes:
            if s == "":
                yy -= 1.3
                continue
            ax.text(x0 + 2.2, yy, s, fontsize=7.4, color=C["ink"], va="top")
            yy -= 2.05

    # arrows from regimes into protocol row
    arrow(ax, 50, 57.1, 50, 54.6, color=C["muted"], lw=1.3)

    # ---------- baselines + metrics strip ----------
    box(ax, 2, 1.2, 98, 7.2, "#F4F6F5", "#8C9A93", lw=1.0, r=0.9)
    ax.text(4, 4.2, "Baselines:", fontsize=8.4, fontweight="bold", color=C["ink"], va="center")
    ax.text(13.5, 4.2, "Oracle = one agent sees both cards, 1 call   |   Solo = one agent sees one card, 1 call", fontsize=8.2, color=C["ink"], va="center")
    ax.text(74.5, 4.2, "Measured per trial: joint accuracy, good/bad flips, agreement, tokens", fontsize=8.2, color=C["ink"], va="center")

    fig.subplots_adjust(0, 0, 1, 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=200, bbox_inches="tight", pad_inches=0.15, facecolor="white")
    plt.close(fig)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
