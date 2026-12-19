import json
import os
import sys

import arabic_reshaper
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from bidi.algorithm import get_display

RES, OUT = sys.argv[1:3]
os.makedirs(OUT, exist_ok=True)
full = json.load(open(os.path.join(RES, "stats.json"), encoding="utf-8"))
dedup = json.load(open(os.path.join(RES, "dedup.json"), encoding="utf-8"))

NAVY, GREEN, AMBER, GREY, BLUE = "#1f3b57", "#2f7d5b", "#c98a2b", "#9aa3ae", "#3b7bbf"
plt.rcParams.update({"font.size": 13, "axes.spines.top": False, "axes.spines.right": False,
                     "font.family": "DejaVu Sans"})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name), dpi=150)
    plt.close(fig)


bins = full["length_histogram"]
fig, ax = plt.subplots(figsize=(8, 4.6))
labels = [b["bin"] for b in bins]
vals = [b["count"] / 1e6 for b in bins]
ax.bar(labels, vals, color=NAVY)
ax.set_ylabel("Lines (millions)")
ax.set_xlabel("Line length (characters)")
ax.set_title("Line length distribution", loc="left", fontweight="bold")
for i, v in enumerate(vals):
    ax.text(i, v + max(vals) * 0.01, f"{v:,.1f} M", ha="center", fontsize=10)
plt.setp(ax.get_xticklabels(), rotation=25, ha="right")
save(fig, "length_histogram.png")

cm = full["char_mix"]
parts = [cm["arabic_share"], cm["latin_share"], cm["digit_share"]]
parts.append(max(0, 1 - sum(parts)))
names = ["Arabic", "Latin", "Digits", "Other"]
fig, ax = plt.subplots(figsize=(6.2, 5))
ax.pie(parts, colors=[GREEN, BLUE, AMBER, GREY], startangle=90, wedgeprops=dict(width=0.38))
ax.legend([f"{n} {p*100:.1f}%" for n, p in zip(names, parts)], loc="center", frameon=False, fontsize=11)
ax.set_title("Character mix", fontweight="bold")
save(fig, "character_mix.png")

pr = full["quality_filter"]["pass_rate"]
items = [("At least 50 characters", pr["len_ge_50"]), ("At least 50% Arabic", pr["arabic_ge_50pct"]),
         ("At most 20% digits", pr["digits_le_20pct"]), ("No link", pr["no_url"]),
         ("Not a duplicate (exact)", dedup["distinct"] / dedup["total_nonempty"]),
         ("All filters", pr["all"])]
fig, ax = plt.subplots(figsize=(8, 4.6))
names = [n for n, _ in items]
vals = [v * 100 for _, v in items]
colors = [AMBER if v < 5 else GREEN for v in vals]
ax.barh(names[::-1], vals[::-1], color=colors[::-1])
ax.set_xlabel("Lines passing (%)")
ax.set_xlim(0, 115)
ax.set_title("Filter pass rates", loc="left", fontweight="bold")
for i, v in enumerate(vals[::-1]):
    ax.text(v + 1, i, f"{v:.2f}%", va="center", fontsize=11)
save(fig, "filter_pass_rates.png")

rep = 1 - dedup["distinct"] / dedup["total_nonempty"]
fig, ax = plt.subplots(figsize=(6.2, 5))
ax.pie([rep, 1 - rep], labels=[f"Repeats\n{rep*100:.2f}%", f"Distinct\n{(1-rep)*100:.2f}%"],
       colors=[AMBER, GREEN], startangle=90, wedgeprops=dict(width=0.38))
ax.set_title("Exact duplicate check (all lines)", fontweight="bold")
save(fig, "duplicates.png")

words = full["top_words_sample"]["words"][:15]
def shape(w):
    return get_display(arabic_reshaper.reshape(w))
plt.rcParams.update({"font.family": "Arial"})
fig, ax = plt.subplots(figsize=(8, 5.2))
ax.barh([shape(w) for w, _ in words][::-1], [c / 1e6 for _, c in words][::-1], color=GREEN)
ax.set_xlabel("Occurrences (millions, first 300,000 lines)")
ax.set_title("Most frequent Arabic words", loc="left", fontweight="bold")
save(fig, "top_words.png")


corr = json.load(open(os.path.join(RES, "correlation.json"), encoding="utf-8"))
names = ["Characters", "Arabic", "Latin", "Digits", "Punctuation", "Words", "Word length", "Link"]
fig, ax = plt.subplots(figsize=(8, 6.1))
ax.imshow(corr["matrix"], cmap="RdBu", vmin=-1, vmax=1)
for i, row in enumerate(corr["matrix"]):
    for j, v in enumerate(row):
        ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=11, color="white" if abs(v) > 0.6 else "black")
ax.set_xticks(range(8), names, rotation=35, ha="right")
ax.set_yticks(range(8), names)
ax.tick_params(length=0)
ax.set_title("Correlation of line features (Spearman)", loc="left", fontweight="bold")
save(fig, "correlation.png")

models = json.load(open(os.path.join(RES, "model_results.json"), encoding="utf-8"))["results"]
wrong = [m["confusion_matrix"][0][1] + m["confusion_matrix"][1][0] for m in models.values()]
fig, ax = plt.subplots(figsize=(5, 3.9))
ax.bar(["Baseline", "Logistic\nregression", "Boosted\ntrees"], wrong, color=[GREY, BLUE, GREEN])
for i, v in enumerate(wrong):
    ax.text(i, v + max(wrong) * 0.015, f"{v:,}", ha="center")
ax.set_ylabel("Wrong lines")
ax.set_title("Errors on the test set", loc="left", fontweight="bold")
save(fig, "comparison.png")
print("charts written:", sorted(os.listdir(OUT)))
