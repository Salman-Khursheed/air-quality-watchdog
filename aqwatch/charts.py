"""One look for every chart saved in reports/."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ACCENT, SECOND, CONTEXT = "#008573", "#C2571A", "#C3CACB"
INK, MUTED, GRID, SURFACE = "#1D2A2E", "#5D6B70", "#E3E7E6", "#FBFBF9"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "DejaVu Sans"], "font.size": 10,
    "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False,
    "axes.spines.left": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0,
    "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold",
    "legend.frameon": False, "lines.linewidth": 2, "lines.solid_capstyle": "round",
})  # fmt: skip


def save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, bbox_inches="tight", metadata={"Software": None})
    plt.close(fig)


def bars(ax, names, values, labels=None, color=ACCENT) -> None:
    """Horizontal bars, first name at the top, each with its value at the tip."""
    ax.barh(range(len(names)), values, height=0.62, color=color)
    ax.set_yticks(range(len(names)), names)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.margins(x=0.1)
    for i, v in enumerate(values):
        text = labels[i] if labels else f"{v:g}"
        ax.annotate(text, (v, i), (4, 0), textcoords="offset points", va="center", color=INK)
