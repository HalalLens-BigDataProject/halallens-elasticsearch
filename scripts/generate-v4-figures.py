import json
import matplotlib.pyplot as plt

from pathlib import Path

output = Path("output/figures")
output.mkdir(parents=True, exist_ok=True)

full = json.loads(
    Path("output/evaluation/v4-full-dataset-evaluation.json")
    .read_text(encoding="utf-8")
)

bloom = json.loads(
    Path(
        "../halallens-spark-bloom-filter/output/evaluation/"
        "knowledge-base-v4-bloom-evaluation.json"
    ).read_text(encoding="utf-8")
)

plt.rcParams.update({
    "font.size": 11,
    "figure.dpi": 150,
    "axes.spines.top": False,
    "axes.spines.right": False
})


def bar_chart(labels, values, colors, title,
              ylabel, filename, formatter=None):

    fig, ax = plt.subplots(figsize=(8, 5))

    bars = ax.bar(labels, values, color=colors, width=0.6)

    ax.set_title(title, pad=16, fontweight="bold")
    ax.set_ylabel(ylabel)

    ax.set_ylim(0, max(values) * 1.20)

    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)

    for bar, value in zip(bars, values):

        label = (
            formatter(value)
            if formatter
            else str(value)
        )

        ax.annotate(
            label,
            (
                bar.get_x() + bar.get_width() / 2,
                bar.get_height()
            ),
            ha="center",
            va="bottom",
            xytext=(0, 5),
            textcoords="offset points"
        )

    fig.tight_layout()

    fig.savefig(
        output / filename,
        dpi=300,
        bbox_inches="tight"
    )

    plt.close(fig)

    print("Created:", filename)


statuses = [
    "HALAL",
    "HARAM",
    "MUSHBOOH",
    "NEEDS_VERIFICATION"
]

colors = [
    "#16a34a",
    "#dc2626",
    "#d97706",
    "#64748b"
]

counts = [
    full["classification"]["counts"][status]
    for status in statuses
]

fig, ax = plt.subplots(figsize=(8, 6))

ax.pie(
    counts,
    labels=[
        "Halal",
        "Haram",
        "Mushbooh",
        "Needs Verification"
    ],
    colors=colors,
    autopct="%1.2f%%",
    startangle=90,
    wedgeprops={
        "width": 0.40,
        "edgecolor": "white"
    }
)

ax.text(
    0, 0,
    "100,000\nProducts",
    ha="center",
    va="center",
    fontsize=18,
    fontweight="bold"
)

ax.set_title(
    "Product Classification Results",
    fontweight="bold"
)

fig.tight_layout()

fig.savefig(
    output / "product-classification-v4.png",
    dpi=300,
    bbox_inches="tight"
)

plt.close(fig)

print("Created: product-classification-v4.png")


bar_chart(
    ["V1", "V2", "V3", "V4"],
    [773, 795, 847, 3480],
    ["#94a3b8", "#94a3b8", "#64748b", "#16a34a"],
    "Knowledge Base Growth",
    "Number of Records",
    "knowledge-base-growth.png",
    lambda x: format(x, ",")
)


bar_chart(
    ["V3 Ingredients", "V4 Ingredients",
     "V3 Additives", "V4 Additives"],
    [37.3312, 93.3794, 86.7996, 99.929],
    ["#94a3b8", "#16a34a", "#94a3b8", "#16a34a"],
    "Raw Taxonomy Identity Coverage",
    "Coverage (%)",
    "knowledge-base-coverage.png",
    lambda x: format(x, ".2f") + "%"
)


matching = full["ingredient_matching"]

bar_chart(
    ["Matched", "Unknown"],
    [
        matching["matched_ingredients"],
        matching["unknown_ingredients"]
    ],
    ["#16a34a", "#94a3b8"],
    "Ingredient Matching After Cleaning",
    "Ingredient Occurrences",
    "ingredient-matching-v4.png",
    lambda x: format(x, ",")
)


metrics = full["bloom_filter"]

bar_chart(
    ["Without Bloom Filter\n(Theoretical)",
     "With Bloom Filter\n(Measured)"],
    [
        metrics["total_candidate_lookups"],
        metrics["exact_lookups"]
    ],
    ["#94a3b8", "#16a34a"],
    "Elasticsearch Lookup Reduction",
    "Number of Lookups",
    "elasticsearch-lookup-reduction.png",
    lambda x: format(x, ",")
)


bar_chart(
    ["HashSet", "Bloom Filter"],
    [
        bloom["hashset_estimated_memory_bytes"] / 1024,
        bloom["bloom_estimated_memory_bytes"] / 1024
    ],
    ["#94a3b8", "#16a34a"],
    "Estimated Memory Consumption",
    "Memory (KiB)",
    "bloom-vs-hashset-memory.png",
    lambda x: format(x, ".2f") + " KiB"
)


bar_chart(
    ["Target", "Theoretical",
     "Synthetic Test", "Real Workload"],
    [
        bloom["target_false_positive_probability"] * 100,
        bloom["theoretical_false_positive_rate"] * 100,
        bloom["observed_false_positive_rate_percent"],
        metrics["observed_false_positive_rate_percent"]
    ],
    ["#94a3b8", "#64748b", "#d97706", "#16a34a"],
    "Bloom Filter False Positive Rate",
    "False Positive Rate (%)",
    "bloom-false-positive-rate.png",
    lambda x: format(x, ".4f") + "%"
)

print("\nAll final figures generated successfully.")
