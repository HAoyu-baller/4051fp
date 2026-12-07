#!/usr/bin/env python3
"""Draw three P3 figures from one validated, complete A/B/C analysis bundle.

Requires an existing Matplotlib installation; installs nothing. Both dev (10)
and eval (30) require complete A/B/C task outcomes. Development figures are
explicitly labeled DEVELOPMENT. Unknown costs are shown as unavailable.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

CONDITIONS = ("A", "B", "C")
LABELS = {"A": "No reflection", "B": "Original reflection", "C": "Revised reflection"}
COLORS = {"A": "#595959", "B": "#0072B2", "C": "#B45F06"}
MARKERS = {"A": "o", "B": "s", "C": "^"}
INPUT_CSVS = ("condition_metrics.csv", "paired_comparisons.csv", "per_task.csv", "run_resources.csv")
COSTS = (("model_calls", "Model calls"), ("input_tokens", "Input tokens"), ("output_tokens", "Output tokens"))


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def csv_bool(value):
    if value in ("True", "true"):
        return True
    if value in ("False", "false"):
        return False
    if value in (None, ""):
        return None
    raise ValueError(f"Invalid CSV boolean {value!r}")


def same_number(value, expected):
    if expected is None:
        return value in (None, "")
    try:
        return math.isfinite(float(value)) and math.isclose(float(value), float(expected), rel_tol=1e-10, abs_tol=1e-12)
    except (TypeError, ValueError):
        return False


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_bundle(analysis_path, manifest_path=None):
    report = json.loads(analysis_path.read_text(encoding="utf-8"))
    require(report.get("split") in ("dev", "eval"), "Analysis must identify dev or eval")
    N = 10 if report["split"] == "dev" else 30
    require(report.get("status") == "complete" and report.get("formal_comparison_allowed") is True
            and not report.get("errors"), "Figures require a compatible, complete A/B/C analysis; partial/invalid analyses are refused")
    require(report.get("expected_tasks") == N, f"Expected the full frozen {N}-task split")
    order = report.get("manifest_task_order")
    require(isinstance(order, list) and len(order) == N and all(isinstance(t, str) for t in order)
            and len(set(order)) == N, "Missing original manifest order; rerun the current analyze_comparison.py")
    require(set(order) == set(report.get("expected_task_ids", [])), "Manifest order and expected task IDs differ")
    require(isinstance(report.get("manifest_sha256"), str) and len(report["manifest_sha256"]) == 64,
            "Frozen manifest hash missing")
    if manifest_path:
        require(sha_file(manifest_path) == report["manifest_sha256"], "Explicit manifest hash differs from the analysis")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_order = [e["task_id"] if isinstance(e, dict) else e for e in manifest[report["split"]]]
        require(manifest_order == order, "Explicit manifest order differs from the analysis")
    groups = report.get("conditions", [])
    require(len(groups) == 3 and {g.get("condition") for g in groups} == set(CONDITIONS), "Need exactly A/B/C")
    groups = {g["condition"]: g for g in groups}
    rows = report.get("per_task", [])
    require(len(rows) == 3 * N, "Expected one outcome row per task-condition")
    keyed = {(r["task_id"], r["condition"]): r for r in rows}
    require(len(keyed) == 3 * N and set(keyed) == {(t, c) for t in order for c in CONDITIONS},
            "Missing, duplicate, or extra task-condition outcomes")
    for c, group in groups.items():
        require(group.get("complete") is True and group.get("complete_tasks") == N,
                f"Condition {c} is not complete")
        selected = [keyed[t, c] for t in order]
        require(all(r.get("status") == "complete" and isinstance(r.get("success"), bool)
                    and isinstance(r.get("first_attempt_success"), bool) for r in selected),
                f"Condition {c} contains incomplete/unknown outcomes")
        first = sum(r["first_attempt_success"] for r in selected)
        final = sum(r["success"] for r in selected)
        for metric, numerator, denominator in (("S1", first, N), ("S3", final, N),
                                               ("recovery", final - first, N - first)):
            value = group[metric]
            require(value["n"] == numerator and value["N"] == denominator,
                    f"{c}/{metric}: aggregate denominator disagrees with per-task source")
            rate = numerator / denominator if denominator else None
            require(same_number(value["rate"], rate), f"{c}/{metric}: inconsistent proportion")
            lo, hi = value["wilson_95_ci"]
            require((lo is None and hi is None) if rate is None else
                    isinstance(lo, (float, int)) and isinstance(hi, (float, int)) and 0 <= lo <= rate <= hi <= 1,
                    f"{c}/{metric}: invalid Wilson interval")
    tables = {name: read_csv(analysis_path.parent / name) for name in INPUT_CSVS}
    cm = tables["condition_metrics.csv"]
    require(len(cm) == 3 and {r.get("condition") for r in cm} == set(CONDITIONS), "Condition CSV does not contain exactly A/B/C")
    for row in cm:
        g = groups[row["condition"]]
        require(csv_bool(row.get("complete")) is True, "Condition CSV reports incomplete data")
        for key in ("S1", "S3", "recovery"):
            for part in ("n", "N", "rate"):
                require(same_number(row.get(f"{key}_{part}"), g[key][part]), f"Stale CSV {key}_{part}")
            for part, val in zip(("lower", "upper"), g[key]["wilson_95_ci"]):
                require(same_number(row.get(f"{key}_wilson_{part}"), val), "Stale Wilson CSV")
        for key, _ in COSTS:
            require(same_number(row.get(key), g["cost"][key]["observed_total"]), f"Stale cost CSV: {key}")
            require(csv_bool(row.get(key + "_complete")) == g["cost"][key]["complete"], f"Stale cost completeness: {key}")
            require(same_number(row.get(key + "_known_tasks"), g["cost"][key]["known_tasks"]), f"Stale cost coverage: {key}")
    task_csv = tables["per_task.csv"]
    require(len(task_csv) == 3 * N, "Per-task CSV has wrong number of rows")
    seen = set()
    for row in task_csv:
        key = (row.get("task_id"), row.get("condition"))
        require(key in keyed and key not in seen, "Duplicate/unknown per-task CSV row")
        seen.add(key)
        require(row.get("status") == keyed[key]["status"] and
                all(csv_bool(row.get(v)) == keyed[key][v] for v in ("success", "first_attempt_success")),
                "Per-task CSV disagrees with JSON outcomes")
    comparisons = {c["contrast"]: c for c in report.get("comparisons", [])}
    pairs = tables["paired_comparisons.csv"]
    require(len(pairs) == 3 and {r.get("contrast") for r in pairs} == set(comparisons) == {"C-B", "B-A", "C-A"},
            "Paired-comparison CSV has wrong contrasts")
    for row in pairs:
        for key in ("N", "paired_risk_difference", "first_only_success", "second_only_success", "exact_mcnemar_p", "holm_p"):
            require(same_number(row.get(key), comparisons[row["contrast"]][key]), f"Stale paired CSV {key}")
    resource_json = {r["run"]: r for r in report.get("run_resources", [])}
    resource_csv = tables["run_resources.csv"]
    require(len(resource_csv) == len(resource_json) and len({r.get("run") for r in resource_csv}) == len(resource_csv),
            "Resource CSV has duplicate/missing run rows")
    for row in resource_csv:
        require(row.get("run") in resource_json, "Unknown resource run")
        for key in ("gpu_resident_seconds", "gpu_resident_hours", "peak_gpu_memory_bytes"):
            require(same_number(row.get(key), resource_json[row["run"]][key]), f"Stale resource CSV {key}")
    return report, groups, keyed, order


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def choose_font(font_manager):
    for family in ("Arial", "DejaVu Sans"):
        try:
            return family, font_manager.findfont(family, fallback_to_default=False)
        except ValueError:
            pass
    raise RuntimeError("Neither Arial nor DejaVu Sans is available")


def footer(report):
    label = "DEVELOPMENT" if report["split"] == "dev" else "EVALUATION"
    text = f"{label}  |  n = {report['expected_tasks']} paired tasks"
    if report.get("synthetic_fixture"):
        text = "SYNTHETIC LAYOUT TEST — not empirical data\n" + text
    return text


def axis_style(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color="#E4E4E4", linewidth=0.5)
    ax.set_axisbelow(True)
    ax.tick_params(axis="both", length=3, width=0.6)


def success_figure(plt, report, groups):
    from matplotlib.ticker import PercentFormatter
    fig, axes = plt.subplots(1, 2, figsize=(180 / 25.4, 88 / 25.4), sharey=True, layout="constrained")
    fig.suptitle(footer(report), fontsize=10)
    source = []
    for ax, metric, title in zip(axes, ("S1", "S3"), ("(a) First attempt", "(b) Within three attempts")):
        axis_style(ax)
        for x, c in enumerate(CONDITIONS):
            m = groups[c][metric]
            p, (lo, hi) = m["rate"], m["wilson_95_ci"]
            ax.errorbar(x, p, yerr=[[p - lo], [hi - p]], marker=MARKERS[c], color=COLORS[c],
                        markersize=6.5, markeredgecolor="white", markeredgewidth=0.5,
                        capsize=4, elinewidth=1.25, linewidth=0)
            ax.text(x, hi + 0.045, f"{m['n']}/{m['N']}", ha="center", va="bottom", fontsize=8)
            source.append({"condition": c, "metric": metric, "n": m["n"], "N": m["N"],
                           "rate": p, "wilson_lower": lo, "wilson_upper": hi})
        ax.set_title(title, loc="left", fontsize=10, pad=9)
        ax.set_xticks(range(3), [f"{c}\n{LABELS[c]}" for c in CONDITIONS], fontsize=7.5)
        ax.set_xlim(-0.5, 2.5)
        ax.set_ylim(-0.035, 1.13)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[0].set_ylabel("Task success (%)")
    fig.supxlabel("Error bars: 95% Wilson intervals; labels: successful tasks / evaluated tasks", fontsize=7.5)
    return fig, source


def outcome_figure(plt, report, keyed, order):
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(180 / 25.4, 61 / 25.4), layout="constrained")
    fig.suptitle(footer(report), fontsize=10)
    source = []
    for row, c in enumerate(CONDITIONS):
        for col, task in enumerate(order):
            success = keyed[task, c]["success"]
            ax.add_patch(Rectangle((col - 0.5, row - 0.5), 1, 1,
                                   facecolor=COLORS[c] if success else "white",
                                   edgecolor="#C7C7C7", linewidth=0.5))
            ax.text(col, row, "1" if success else "0", color="white" if success else "#595959",
                    ha="center", va="center", fontsize=8, fontweight="bold" if success else "normal")
            source.append({"manifest_index": col + 1, "task_id": task, "condition": c,
                           "first_attempt_success": int(keyed[task, c]["first_attempt_success"]),
                           "final_success": int(success)})
    ax.set_xlim(-0.5, len(order) - 0.5)
    ax.set_ylim(2.5, -0.5)
    ax.set_xticks(range(len(order)), [str(i + 1) for i in range(len(order))], fontsize=6.5 if len(order) == 30 else 8)
    ax.set_yticks(range(3), [f"{c}  {LABELS[c]}" for c in CONDITIONS], fontsize=8)
    ax.tick_params(length=0, pad=5)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title("Paired final outcomes: 1 = success; 0 = failure", loc="left", fontsize=9, pad=10)
    ax.set_xlabel("Task index in the frozen manifest (not sorted by outcome)", fontsize=8, labelpad=8)
    return fig, source


def cost_scale(maximum):
    if maximum >= 1000000:
        return 1000000, "millions"
    if maximum >= 10000:
        return 1000, "thousands"
    return 1, "count"


def cost_figure(plt, report, groups):
    from matplotlib.ticker import MaxNLocator
    fig, axes = plt.subplots(1, 3, figsize=(180 / 25.4, 86 / 25.4), layout="constrained")
    fig.suptitle(footer(report), fontsize=10)
    source, transforms = [], []
    for panel, (ax, (key, label)) in enumerate(zip(axes, COSTS)):
        measured = [groups[c]["cost"][key]["observed_total"] for c in CONDITIONS
                    if groups[c]["cost"][key]["complete"] and groups[c]["cost"][key]["observed_total"] is not None]
        maximum = max(measured, default=0)
        scale, unit = cost_scale(maximum)
        transforms.append({"metric": key, "divide_by": scale, "axis_unit": unit})
        top = max(maximum / scale * 1.28, 1)
        axis_style(ax)
        for x, c in enumerate(CONDITIONS):
            cost = groups[c]["cost"][key]
            known = cost["complete"] and cost["observed_total"] is not None
            if known:
                y = cost["observed_total"] / scale
                ax.vlines(x, 0, y, color=COLORS[c], linewidth=1)
                ax.plot(x, y, marker=MARKERS[c], color=COLORS[c], markersize=6,
                        markeredgecolor="white", markeredgewidth=0.5)
                value_label = f"{int(cost['observed_total']):,}" if scale == 1 else f"{y:.3g}"
                ax.text(x, y + top * 0.045, value_label, ha="center", va="bottom", fontsize=8)
            else:
                ax.text(x, top * 0.10, f"NA\n{cost['known_tasks']}/{report['expected_tasks']}\nmeasured", ha="center",
                        va="bottom", fontsize=7, color="#595959")
            source.append({"condition": c, "metric": key, "observed_total": cost["observed_total"],
                           "known_tasks": cost["known_tasks"], "expected_tasks": report["expected_tasks"],
                           "measurement_complete": cost["complete"], "plotted_value": cost["observed_total"] / scale if known else None,
                           "scale_divisor": scale, "axis_unit": unit})
        ax.set_title(f"({chr(97 + panel)}) {label}", loc="left", fontsize=9, pad=9)
        ax.set_xticks(range(3), CONDITIONS)
        ax.set_xlim(-0.55, 2.55)
        ax.set_ylim(-0.025 * top, top)
        ax.set_ylabel("Calls" if key == "model_calls" else
                      "Tokens" + (f" ({unit})" if scale != 1 else ""), fontsize=8)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=scale == 1))
    fig.supxlabel("Measured totals include reflection and interrupted calls.\nGPU residency is recorded per run; it is not allocated to A/B/C.", fontsize=7.5)
    return fig, source, transforms


def captions(report):
    N = report["expected_tasks"]
    split = "development" if report["split"] == "dev" else "held-out evaluation"
    shared = (f"The unit is a task: the same {N} fixed {split} tasks are paired across A (no reflection), "
              "B (original reflection), and C (revised reflection). Up to three attempts are allowed. "
              "This is small-sample, single-model/seed course evidence with limited representativeness; "
              "related tasks and layouts may induce dependence. ")
    if report["split"] == "dev":
        shared += "DEVELOPMENT results informed method design and are exploratory, not held-out confirmation. "
    return {
        "figure1_success": shared + "Points show first-attempt (S1) and within-three-attempt (S3) success proportions. "
        "Whiskers are pointwise two-sided 95% Wilson intervals without continuity correction; labels give n/N. "
        "Colors and marker shapes redundantly identify conditions. These intervals describe task-level sampling uncertainty "
        "under a binomial working model, not between-seed variability, and do not test paired differences.",
        "figure2_outcomes": shared + "Each column is one task in the original frozen manifest order; no outcome sorting or "
        "task exclusion is used. Rows are conditions. Filled colored cells labeled 1 mean final success; white cells labeled 0 "
        "mean final failure. Labels remain interpretable without color. Exact task IDs and first/final outcomes are supplied in source data.",
        "figure3_costs": shared + "Panels show measured total model calls, input tokens, and output tokens, including "
        "reflection and prior interrupted computation. Axis unit scaling is labeled and recorded. No error bars are shown for "
        "these observed sums. If any contributing measurements are unknown, that condition/metric is labeled NA with measured "
        "task coverage; the raw observed partial sum remains in source data and is not displayed as a complete total. "
        "GPU residency includes shared run/loading overhead and is reported per unique run in run_resources.csv, never assigned "
        "to conditions or added to model inference time. Costs can fall through earlier success or premature failure and should be "
        "interpreted together with outcomes.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", required=True, type=Path, help="analysis.json with the four sibling CSV files")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, help="Optional additional verification of the frozen manifest")
    parser.add_argument("--overwrite", action="store_true", help="Explicitly replace existing figure artifacts, never input data")
    args = parser.parse_args()
    analysis = args.analysis.resolve(strict=True)
    output = args.output.resolve()
    require(not analysis.is_relative_to(output), "Output must not contain or overwrite the analysis source directory")
    if output.exists() and any(output.iterdir()) and not args.overwrite:
        parser.error("Output is not empty; choose a new directory or explicitly use --overwrite")
    try:
        report, groups, keyed, order = validate_bundle(analysis, args.manifest)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Figure input validation failed: {exc}\n")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    import numpy
    import PIL
    from PIL import Image
    family, font_path = choose_font(font_manager)
    output.mkdir(parents=True, exist_ok=True)
    source_dir = output / "source_data"
    source_dir.mkdir(exist_ok=True)
    inputs = [analysis, *[analysis.parent / name for name in INPUT_CSVS]]
    for source in inputs:
        shutil.copy2(source, source_dir / source.name)
    cap = captions(report)
    if report.get("synthetic_fixture"):
        cap = {key: "SYNTHETIC LAYOUT TEST ONLY. No empirical interpretation. " + text for key, text in cap.items()}
    prefix = "synthetic_" if report.get("synthetic_fixture") else ""
    style = {"font.family": "sans-serif", "font.sans-serif": [family, "DejaVu Sans"],
             "font.size": 9, "axes.labelsize": 9, "xtick.labelsize": 8, "ytick.labelsize": 8,
             "text.color": "#202020", "axes.labelcolor": "#202020", "axes.edgecolor": "#707070",
             "axes.linewidth": 0.6, "figure.facecolor": "white", "axes.facecolor": "white",
             "savefig.facecolor": "white", "savefig.transparent": False,
             "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
             "svg.hashsalt": "aiaa4051-p3", "figure.constrained_layout.use": True}
    manifest = {"schema_version": 1, "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "split": report["split"], "N_tasks": len(order), "synthetic_fixture": bool(report.get("synthetic_fixture")),
                "destination": "General course-paper figures; no specific publisher compliance claim",
                "script_sha256": sha_file(__file__), "analysis_sha256": sha_file(analysis),
                "manifest_sha256": report["manifest_sha256"], "manifest_task_order": order,
                "input_files": [{"path": str(p), "sha256": sha_file(p)} for p in inputs],
                "source_runs": [p["run"] for p in report.get("provenance", [])],
                "versions": {"python": sys.version, "matplotlib": matplotlib.__version__, "numpy": numpy.__version__, "Pillow": PIL.__version__},
                "font": {"family": family, "path": font_path, "sha256": sha_file(font_path),
                         "pdf_requested_type": 42, "svg_text": "Editable text; recipient needs the font or its fallback"},
                "palette": COLORS, "markers": MARKERS, "figures": [],
                "qa": {"status": "Awaiting final-size visual inspection of these exact artifacts",
                       "required": ["Check fonts and clipping", "Check interval and n/N labels", "Inspect grayscale readability",
                                    "Compare plotted values and task order to source tables", "Check caption and cost completeness"]}}
    with plt.rc_context(style):
        first, first_source = success_figure(plt, report, groups)
        second, second_source = outcome_figure(plt, report, keyed, order)
        third, third_source, scaling = cost_figure(plt, report, groups)
        specs = [("figure1_success", first, first_source, "Two point-and-whisker panels of task success, with task counts and Wilson intervals."),
                 ("figure2_outcomes", second, second_source, "Binary matrix showing the same tasks across A/B/C, in frozen manifest order."),
                 ("figure3_costs", third, third_source, "Three panels of measured total calls and input/output tokens; unavailable totals are explicit.")]
        for name, fig, data, alt in specs:
            write_csv(source_dir / (name + ".csv"), data, list(data[0]))
            item = {"name": name, "caption": cap[name], "alt_text": alt,
                    "width_mm": float(fig.get_figwidth() * 25.4), "height_mm": float(fig.get_figheight() * 25.4),
                    "source_table": "source_data/" + name + ".csv", "files": []}
            for suffix in ("png", "pdf", "svg"):
                path = output / (prefix + name + "." + suffix)
                fig.savefig(path, format=suffix, dpi=300, facecolor="white", transparent=False, bbox_inches=None)
                record = {"path": path.name, "sha256": sha_file(path), "bytes": path.stat().st_size}
                if suffix == "png":
                    with Image.open(path) as im:
                        record.update(pixels=list(im.size), dpi=list(im.info.get("dpi", ())), mode=im.mode,
                                      opaque=im.mode != "RGBA" or im.getchannel("A").getextrema() == (255, 255))
                        require(record["opaque"], "Unexpected PNG transparency")
                        require(all(abs(d - 300) < 0.1 for d in record["dpi"]) and len(record["dpi"]) == 2,
                                "PNG did not retain 300 dpi metadata")
                elif suffix == "pdf":
                    raw = path.read_bytes()
                    record["contains_FontFile2"] = b"/FontFile2" in raw
                    record["contains_Type3"] = b"/Subtype /Type3" in raw
                item["files"].append(record)
            if name == "figure3_costs":
                item["axis_scaling"] = scaling
            manifest["figures"].append(item)
            plt.close(fig)
    (output / "captions.txt").write_text("\n\n".join(name + "\n" + cap[name] for name in cap) + "\n", encoding="utf-8")
    manifest["derived_source_files"] = [{"path": str(p.relative_to(output)), "sha256": sha_file(p)}
                                        for p in sorted(source_dir.iterdir())]
    (output / "figure_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "split": report["split"], "N_tasks": len(order),
                      "figures": 3, "formats": ["PNG 300 dpi", "PDF", "SVG"], "visual_review": "pending"}))


if __name__ == "__main__":
    main()
