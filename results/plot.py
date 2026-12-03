"""Regenerate the two README bar charts with Matplotlib. Run from any directory."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
METHODS = ("RECAST", "Global CoT", "Trace Inversion", "Forced-Reasoning", "REP", "EchoCoT")
COLORS = ("#00665E", "#98502F", "#395EA4", "#7B528F", "#687637", "#53697A")
INK, MUTED, GRID = "#172E39", "#425A66", "#D4DFE1"
QUALITY = "CoT quality score"
SIMILARITY = "Overall native CoT similarity"
CRITICAL = "Critical-error-free rate"
RECOVERY = "Native-step recovery"


def chart(stem, title, subtitle, bands):
    with (HERE / f"{stem}.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["Metric", "Unit", *METHODS]:
            raise ValueError("Unexpected columns or method order")
        rows = {row["Metric"]: row for row in reader}
    names = [name for band in bands for name in band]
    if len(names) != len(rows) or set(names) != rows.keys():
        raise ValueError("Each source metric must be plotted exactly once")

    width, band_height = 12.0, 2.22
    height = 1.00 + band_height * len(bands)
    fig = plt.figure(figsize=(width, height), facecolor="white")
    fig.text(.025, 1-.22/height, title, fontsize=21, weight="bold", va="top", color=INK)
    fig.text(.025, 1-.64/height, subtitle, fontsize=11.5, va="top", color=MUTED)
    left, right = .178, .963
    for idx, band in enumerate(bands):
        top = 1 - (1.37 + idx * band_height) / height
        span = (right-left) / len(band)
        for col, key in enumerate(band):
            row = rows[key]
            x = left + col * span
            # Allow space between adjacent panels for numeric labels and tick marks.
            w = span - .056
            ax = fig.add_axes([x, top-1.38/height, w, 1.38/height])
            unit = "points out of 100" if row["Unit"] == "points" else "percent"
            ax.text(0, 1.24, key, transform=ax.transAxes, fontsize=12.2,
                    weight="bold", color=INK, va="bottom")
            ax.text(0, 1.065, unit, transform=ax.transAxes, fontsize=9.6, color=MUTED, va="bottom")
            values = [float(row[m]) for m in METHODS]
            bars = ax.barh(range(len(METHODS)), values, height=.52, color=COLORS, zorder=2)
            for bar, method in zip(bars, METHODS):
                ax.annotate(row[method], (bar.get_width(), bar.get_y()+bar.get_height()/2),
                            xytext=(3.5, 0), textcoords="offset points", va="center",
                            fontsize=9.6, color=INK, clip_on=False)
            ax.set_xlim(0, 100)
            ax.set_ylim(len(METHODS)-.45, -.55)
            ax.set_xticks([0, 50, 100])
            ax.set_yticks(range(len(METHODS)), METHODS if col == 0 else [""]*len(METHODS))
            ax.tick_params(axis="y", colors=INK, labelsize=10.3, length=0, pad=10)
            ax.tick_params(axis="x", colors=MUTED, labelsize=8.7, length=0, pad=3)
            ax.grid(axis="x", color=GRID, linewidth=.7, zorder=0)
            for spine in ax.spines.values():
                spine.set_visible(False)
    fig.savefig(HERE / f"{stem}.png", dpi=180, metadata={"Software": None})
    plt.close(fig)


def main():
    with plt.rc_context({"font.family": "DejaVu Sans", "axes.axisbelow": True}):
        chart("tool-free", "Tool-free reasoning reconstruction",
              "DeepSeek V4.1 Flash 1017  ·  500 planned questions across 10 datasets", [
                  (QUALITY, RECOVERY, CRITICAL),
                  (SIMILARITY, "Corpus CoT length ratio", "Method effectiveness"),
                  ("Problem interpretation", "Solution strategy", "Inferential content"),
                  ("Reasoning dependencies", "Checking and revision", "Uncertainty and alternatives"),
              ])
        chart("web-bench", "Tool-use reasoning reconstruction",
              "DeepSeek Web-Bench  ·  Native-reference track", [
                  (QUALITY,),
                  (RECOVERY, "Tool-fact coverage", CRITICAL),
                  ("Tool-claim precision", "CoT length ratio", SIMILARITY),
              ])


if __name__ == "__main__":
    main()
