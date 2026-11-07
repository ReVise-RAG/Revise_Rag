"""Render the evaluation tables written by make_tables.py as a PDF.

Run after make_tables.py:   python make_pdf.py
For a saved trial folder:   python make_pdf.py --dir results/trial1 --title "Trial 1"
Several trials in one PDF:  python make_pdf.py --trials results/trial1 results/trial2 --out results_tables.pdf
"""
import argparse
import datetime as dt
import os
import re

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TABLES = [
    ("table1.csv", "Table 1. Main comparison",
     "Accuracy and abstention by subset. Error correction: of the questions the baseline got wrong, "
     "the share revise_full got right."),
    ("table2.csv", "Table 2. Revision decision quality",
     "Revisions replace a substantive answer; fallbacks that replace \"I don't know\" are not counted. "
     "A revision is necessary when the question is marked needs_revision."),
    ("table3_all.csv", "Table 3. Case-level behaviour on conflict questions (revise_full)",
     "Every conflict case. Pick 5 for the paper, including at least one failure."),
    ("table4_cost.csv", "Table 4. Cost per question",
     "Means per question. Rows that hit an API error are excluded."),
    ("table5_evaluator_agreement.csv", "Table 5. Automatic graders against human review",
     "Computed on the rows that have a human_label in human_review.csv."),
    ("table6_judges.csv", "Table 6. Judges' verdicts in the comparison app",
     "From judge_ratings.csv. These are live answers rated by judges, not the experiment's logged runs; "
     "blind verdicts were given before the systems were revealed."),
]
OPTIONAL = {"table6_judges.csv"}   # exists only once judges have recorded verdicts
INK, MUTED = colors.HexColor("#1d2733"), colors.HexColor("#5b6675")
HEAD, ZEBRA, GRID = colors.HexColor("#24476b"), colors.HexColor("#f2f5f9"), colors.HexColor("#c8d1dc")
WIDTH = landscape(A4)[0] - 3 * cm

title_style = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=INK)
trial_style = ParagraphStyle("trial", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=HEAD,
                             spaceBefore=10, spaceAfter=2)
meta_style = ParagraphStyle("meta", fontName="Helvetica", fontSize=9, leading=12, textColor=MUTED)
heading_style = ParagraphStyle("heading", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=INK,
                               spaceBefore=14)
caption_style = ParagraphStyle("caption", fontName="Helvetica", fontSize=9, leading=12, textColor=MUTED,
                               spaceAfter=6)
head_cell = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=colors.white)
head_right = ParagraphStyle("head_right", parent=head_cell, alignment=TA_RIGHT)
body_left = ParagraphStyle("left", fontName="Helvetica", fontSize=9, leading=11, textColor=INK, alignment=TA_LEFT)
body_right = ParagraphStyle("right", parent=body_left, alignment=TA_RIGHT)


def is_percent(col):
    return "(%)" in col or col in ("Accuracy", "Abstention", "Error correction")


def fmt(value, col):
    if isinstance(value, (bool, np.bool_)):
        return "Yes" if value else "No"
    if value is None or (isinstance(value, float) and np.isnan(value)) or value == "":
        return "–"
    if isinstance(value, (float, np.floating)):
        if is_percent(col):
            return f"{value:.1f}"
        return str(int(value)) if float(value).is_integer() else f"{value:.2f}"
    return str(value)


def numeric(series):
    vals = series.dropna()   # an all-empty column (e.g. agreement before any human labels) is still a number column
    return all(isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, (bool, np.bool_))
                                 for v in vals)


def render(df):
    df = df.rename(columns={c: "config" for c in df.columns if str(c).startswith("Unnamed")})
    right = {c: numeric(df[c]) for c in df.columns}
    rows = [[Paragraph(str(c), head_right if right[c] else head_cell) for c in df.columns]]
    for _, r in df.iterrows():
        rows.append([Paragraph(fmt(r[c], c), body_right if right[c] else body_left) for c in df.columns])
    first = min(5.5 * cm, WIDTH * 0.3)
    rest = (WIDTH - first) / max(1, len(df.columns) - 1)
    table = Table(rows, colWidths=[first] + [rest] * (len(df.columns) - 1), repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("BOX", (0, 0), (-1, -1), 0.6, GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def metadata(folder, lead):
    parts = [lead]
    log = os.path.join(folder, "run_log.csv")
    if os.path.exists(log):
        d = pd.read_csv(log)
        parts.append(f"run finished {dt.datetime.fromtimestamp(os.path.getmtime(log)):%d %B %Y, %H:%M}")
        parts.append(f"model: {', '.join(map(str, d['model'].unique()))}")
        if "judge_model" in d:
            parts.append(f"LLM judge: {', '.join(map(str, d['judge_model'].dropna().unique()))}")
        parts.append(f"{d['q_id'].nunique()} questions")
    ex = os.path.join(folder, "results_by_example.csv")
    if os.path.exists(ex):
        src = pd.read_csv(ex)["label_source"].value_counts()
        parts.append(f"final labels: {int(src.get('human', 0))} human, {int(src.get('auto', 0))} rule-based")
    return " · ".join(parts)


def footer(canvas, doc):
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(landscape(A4)[0] - 1.5 * cm, 1 * cm, f"Page {doc.page}")


def trial_name(folder):
    m = re.search(r"trial[_-]?(\d+)", os.path.basename(os.path.normpath(folder)), re.I)
    return f"Trial {m.group(1)}" if m else os.path.basename(os.path.abspath(folder))


def tables(folder, label=None):
    """One folder's tables; with a label (e.g. "Trial 2") each heading reads "Trial 2 · Table 1. ..."."""
    story = []
    for name, heading, caption in TABLES:
        path = os.path.join(folder, name)
        if not os.path.exists(path) and name in OPTIONAL:
            continue
        heading = f"{label} · {heading}" if label else heading
        if not os.path.exists(path):
            story.append(Paragraph(f"{heading}: {name} not found. Run make_tables.py first.", caption_style))
            continue
        story.append(KeepTogether([Paragraph(heading, heading_style), Paragraph(caption, caption_style),
                                   render(pd.read_csv(path))]))
    return story


def main(folders, out, title, by_trial):
    now = f"Generated {dt.datetime.now():%d %B %Y, %H:%M}"
    story = [Paragraph(title, title_style), Spacer(1, 4)]
    if by_trial:
        names = [trial_name(f) for f in folders]
        story.append(Paragraph(f"{now} · {', '.join(names)}, each starting on a new page", meta_style))
        for i, folder in enumerate(folders):
            if i:
                story.append(PageBreak())
            story += [Paragraph(names[i], trial_style), Paragraph(metadata(folder, f"from {folder}"), meta_style)]
            story += tables(folder, names[i])
    else:
        story.append(Paragraph(metadata(folders[0], f"{now} from {os.path.abspath(folders[0])}"), meta_style))
        story += tables(folders[0])
    SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                      topMargin=1.5 * cm, bottomMargin=1.5 * cm, title=title).build(
        story, onFirstPage=footer, onLaterPages=footer)
    print(f"Wrote {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", default=".", help="folder holding the table CSVs")
    p.add_argument("--trials", nargs="+", help="several trial folders, one section each (overrides --dir)")
    p.add_argument("--out", help="PDF path (default: results_tables.pdf in --dir, or here for --trials)")
    p.add_argument("--title", default="ReVise-RAG evaluation results")
    a = p.parse_args()
    if a.trials:
        main(a.trials, a.out or "results_tables.pdf", a.title, by_trial=True)
    else:
        main([a.dir], a.out or os.path.join(a.dir, "results_tables.pdf"), a.title, by_trial=False)
