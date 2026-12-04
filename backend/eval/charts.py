"""Static report charts (PNG) from eval/results/summary.json."""
import json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
S = json.loads((Path(__file__).parent / "results" / "summary.json").read_text(encoding="utf-8"))
INK, INK2, MUTED, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7", "#fcfcfb"
plt.rcParams.update({"font.family": "Arial", "font.size": 11, "axes.edgecolor": BASE, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "figure.facecolor": SURF, "axes.facecolor": SURF})

def frame(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)

# 1. Plan status by budget level (stacked, % of 144 scenarios)
sb = S["matrix"]["status_by_ppd"]
lv = list(sb)
cats = [("optimal", "All nutrients + ICMR food-group balance", "#0ca30c"),
        ("guidelines_relaxed", "All nutrients, food-group advice relaxed", "#fab219"),
        ("budget_limited", "Budget-limited best effort", "#d03b3b")]
fig, ax = plt.subplots(figsize=(8, 4.2), dpi=200)
bottom = [0] * len(lv)
for key, label, col in cats:
    vals = [100 * sb[l][key] / sum(sb[l].values()) for l in lv]
    ax.bar([f"₹{l}" for l in lv], vals, bottom=bottom, color=col, width=0.55, label=label, edgecolor=SURF, linewidth=2)
    for i, v in enumerate(vals):
        if v >= 8:
            ax.text(i, bottom[i] + v / 2, f"{v:.0f}%", ha="center", va="center", fontsize=10,
                    color="#0b0b0b" if col == "#fab219" else "#ffffff")
    bottom = [b + v for b, v in zip(bottom, vals)]
frame(ax); ax.set_ylim(0, 100); ax.set_ylabel("% of 144 scenarios")
ax.set_xlabel("Weekly budget expressed as INR per person per day")
ax.set_title("Plan outcome by budget level (720 scenarios)", loc="left", color=INK, fontsize=13, fontweight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False, fontsize=9)
fig.tight_layout(); fig.savefig(OUT / "chart_status_by_budget.png"); plt.close(fig)

# 2. Habitual basket vs ThaliWise at same or lower cost (H1 family of 5)
h = S["habitual"]["H1 rural family of 5"]
names = {"energy": "Energy", "protein": "Protein", "fibre": "Fibre", "calcium": "Calcium", "iron": "Iron",
         "vit_a": "Vit A", "folate": "Folate", "vit_c": "Vit C", "zinc": "Zinc"}
ks = list(names)
a = [min(h["habitual_adequacy"][k], 160) for k in ks]
b = [min(h["thaliwise_same_budget_adequacy"][k], 160) for k in ks]
x = range(len(ks)); w = 0.38
fig, ax = plt.subplots(figsize=(8, 4.2), dpi=200)
ax.bar([i - w / 2 - 0.01 for i in x], a, w, color="#eb6834", label=f"Typical basket (₹{h['habitual_cost']:.0f}/week)")
ax.bar([i + w / 2 + 0.01 for i in x], b, w, color="#2a78d6", label=f"ThaliWise plan (₹{h['thaliwise_same_budget_cost']:.0f}/week)")
ax.axhline(100, color=INK2, linewidth=1.2, linestyle="--", label="100% of ICMR-NIN need")
frame(ax); ax.set_xticks(list(x)); ax.set_xticklabels([names[k] for k in ks])
ax.set_ylabel("% of household requirement (capped at 160)"); ax.set_ylim(0, 165)
ax.set_title("Family of 5, Delhi: typical basket vs ThaliWise", loc="left", color=INK, fontsize=13, fontweight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=3, frameon=False, fontsize=9)
fig.tight_layout(); fig.savefig(OUT / "chart_habitual_vs_thaliwise.png"); plt.close(fig)
print("ok")
