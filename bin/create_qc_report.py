#!/usr/bin/env python3
"""Make the batch QC Excel workbooks for the capture QC pipeline.

Reads the per-sample <id>.qc_metrics.json files made by the cle-mopath-nflib
COLLECT_QC_METRICS module (collect_qc.py) and writes:

  <batch>_QC.xlsx      'All QC' sheet: one row per sample with the sample
                       information columns followed by the QC metrics listed
                       in the assay QC parameters (assay_qc_parameters.config),
                       plus a 'QC Thresholds' sheet. Metrics outside their
                       threshold are highlighted and the sample QC status is
                       reported.
  <batch>_Genoox.xlsx  Workbook for the Genoox upload with the sheets
                       'QC Metrics - qPCR', 'Single Sample Stats' and
                       'Final Coverage Stats - TCP'. Only written when the
                       wet lab QC spreadsheet (--qc-spreadsheet) is given.

The batch samples are the ids in the sample metadata CSV made by
PARSE_INPUT_SAMPLESHEET (--metadata, column 'id'), in that order.

The wet lab QC spreadsheet (e.g. <date>_QCMetrics_SOMA-Exome-cGS.xlsx) has a
'QC Metrics' sheet with one row per sample, which may cover more samples
than this batch. The rows whose 'SAMPLE ID' matches a batch sample id are
copied, with the sheet's own columns and values, to the 'QC Metrics - qPCR'
sheet of the Genoox workbook, and their wet lab columns are added to the
'All QC' sheet. Every batch sample must have exactly one row.

Thresholds follow the cle-mopath-nflib format: null (report only), [min] or
[min, max], and are checked with pymopath.report.check_qc.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from pymopath.report import check_qc

__version__ = "1.1.0"

QC_SUFFIX = ".qc_metrics.json"

# wet lab QC spreadsheet
LAB_QC_SHEET = "QC Metrics"
LAB_QC_ID = "SAMPLE ID"

# metrics used for the Genoox workbook (names from collect_qc.py)
TOTAL_BASES = "MAPPING/ALIGNING SUMMARY: Total bases"
Q30_R1 = "MAPPING/ALIGNING SUMMARY: Q30 bases R1 (%)"
Q30_R2 = "MAPPING/ALIGNING SUMMARY: Q30 bases R2 (%)"
CONTAMINATION = "HAPLOTECT: contamination_fraction"

FLAG_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
FLAG_FONT = Font(color="9C0006")
HEADER_FONT = Font(bold=True)

# Genoox workbook header row: bold, centered, thin border
GENOOX_HEADER_FONT = Font(name="Calibri", sz=11, bold=True)
GENOOX_HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="top")
GENOOX_HEADER_BORDER = Border(*(Side(style="thin"),) * 4)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-q", "--qc-json", nargs="+", required=True, help="Per-sample <id>.qc_metrics.json files from collect_qc.py")
    parser.add_argument("-p", "--qc-parameters", required=True, help="Assay QC parameters JSON (params.assay_qc_parameters)")
    parser.add_argument("-b", "--batch", required=True, help="Batch name, used for the output file names")
    parser.add_argument("-m", "--metadata", help="Sample metadata CSV from PARSE_INPUT_SAMPLESHEET (column 'id')")
    parser.add_argument("-s", "--qc-spreadsheet", help="Wet lab QC spreadsheet (xlsx) with a 'QC Metrics' sheet (column 'SAMPLE ID')")
    parser.add_argument("-o", "--outdir", default=".", help="Output directory [default: .]")
    parser.add_argument("--no-genoox", action="store_true", help="Do not write the Genoox workbook")
    parser.add_argument("-v", "--version", action="version", version="%(prog)s: " + __version__)
    return parser.parse_args()


def to_number(value):
    """Metric value as int or float when numeric, otherwise unchanged"""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    if math.isnan(number) or math.isinf(number):
        return None
    return int(number) if number.is_integer() and "." not in str(value) else number


def read_qc_json(path):
    """metric -> value for the ASSAY table of one collect_qc.py JSON"""
    with open(path) as fh:
        assay = json.load(fh).get("ASSAY") or {}
    columns = assay.get("columns", [])
    if not {"metric", "value"} <= set(columns):
        sys.exit(f"{path}: no ASSAY metric/value table")
    df = pd.DataFrame(assay.get("data", []), columns=columns).drop_duplicates(subset="metric")
    return {m: to_number(v) for m, v in zip(df["metric"], df["value"])}


def clean_id(value):
    """Sample id with all whitespace removed"""
    return "".join(str(value).split())


def read_sample_info(metadata):
    """(sample information table, name of its sample id column)"""
    if not metadata:
        return None, None
    df = pd.read_csv(metadata, dtype=str)
    id_col = "id"
    if id_col not in df.columns:
        sys.exit(f"No '{id_col}' column in {metadata}")
    df = df.dropna(subset=[id_col]).copy()
    df[id_col] = df[id_col].map(clean_id)
    if df[id_col].duplicated().any():
        sys.exit(f"Duplicate sample ids in sample information: {sorted(df[id_col][df[id_col].duplicated()].unique())}")
    return df.reset_index(drop=True), id_col


def read_lab_qc(path, samples):
    """Rows of the wet lab QC spreadsheet for the batch samples.

    Returns a table with the spreadsheet's own columns (in its order, blank
    header columns dropped) and one row per sample in `samples` order. Cell
    values are kept as they are in the spreadsheet.
    """
    workbook = load_workbook(path, read_only=True, data_only=True)
    if LAB_QC_SHEET not in workbook.sheetnames:
        sys.exit(f"No '{LAB_QC_SHEET}' sheet in {path} (sheets: {', '.join(workbook.sheetnames)})")
    rows = list(workbook[LAB_QC_SHEET].iter_rows(values_only=True))
    workbook.close()
    if not rows:
        sys.exit(f"The '{LAB_QC_SHEET}' sheet of {path} is empty")

    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    columns = [(idx, name) for idx, name in enumerate(header) if name]
    names = [name for _, name in columns]
    if LAB_QC_ID not in names:
        sys.exit(f"No '{LAB_QC_ID}' column in the '{LAB_QC_SHEET}' sheet of {path}")
    if len(set(names)) != len(names):
        sys.exit(f"Duplicate column names in the '{LAB_QC_SHEET}' sheet of {path}")
    id_idx = header.index(LAB_QC_ID)

    wanted = set(samples)
    found = {}
    for row in rows[1:]:
        if id_idx >= len(row) or row[id_idx] is None or not str(row[id_idx]).strip():
            continue
        sample_id = clean_id(row[id_idx])
        if sample_id not in wanted:
            continue
        if sample_id in found:
            sys.exit(f"Sample {sample_id} is in the '{LAB_QC_SHEET}' sheet of {path} more than once")
        record = {}
        for idx, name in columns:
            value = row[idx] if idx < len(row) else None
            record[name] = value.strip() if isinstance(value, str) else value
        record[LAB_QC_ID] = sample_id
        found[sample_id] = record

    missing = [s for s in samples if s not in found]
    if missing:
        sys.exit(f"No row in the '{LAB_QC_SHEET}' sheet of {path} for samples: {', '.join(missing)}")
    print(f"Found wet lab QC for {len(found)} samples in {path}", file=sys.stderr)
    return pd.DataFrame([found[s] for s in samples], columns=names, dtype=object)


def autosize(worksheet, max_width=60):
    for idx, column in enumerate(worksheet.iter_cols(values_only=True), start=1):
        width = max((len(str(v)) for v in column if v is not None), default=8)
        worksheet.column_dimensions[get_column_letter(idx)].width = min(max_width, width + 2)


def main():
    args = parse_args()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    with open(args.qc_parameters) as fh:
        thresholds = json.load(fh).get("metrics") or {}
    if not thresholds:
        sys.exit(f"No 'metrics' in {args.qc_parameters}")
    metric_names = list(thresholds.keys())

    # per-sample QC metrics
    qc = {}
    for path in args.qc_json:
        name = Path(path).name
        sample_id = name[: -len(QC_SUFFIX)] if name.endswith(QC_SUFFIX) else Path(path).stem
        if sample_id in qc:
            sys.exit(f"Duplicate QC file for sample {sample_id}")
        qc[sample_id] = read_qc_json(path)

    # sample information, in its own order; samples with QC but no sample
    # information are added at the end
    info_df, id_col = read_sample_info(args.metadata)
    if info_df is None:
        id_col = "Sample"
        info_df = pd.DataFrame({id_col: sorted(qc)})
    missing_qc = [s for s in info_df[id_col] if s not in qc]
    if missing_qc:
        sys.exit(f"No QC metrics for samples in the sample information: {', '.join(missing_qc)}")
    extra = sorted(set(qc) - set(info_df[id_col]))
    if extra:
        print(f"WARNING: QC metrics for samples not in the sample information: {', '.join(extra)}", file=sys.stderr)
        info_df = pd.concat([info_df, pd.DataFrame({id_col: extra})], ignore_index=True)
    samples = info_df[id_col].tolist()

    # wet lab QC rows for the batch samples; their columns (except the sample
    # id) follow the sample information columns in the 'All QC' sheet
    lab_df = read_lab_qc(args.qc_spreadsheet, samples) if args.qc_spreadsheet else None
    if lab_df is not None:
        lab_cols = [c for c in lab_df.columns if c != LAB_QC_ID and c not in info_df.columns]
        info_df = pd.concat([info_df, lab_df[lab_cols]], axis=1)

    # QC metric table and flags
    for sample in samples:
        absent = [m for m in metric_names if qc[sample].get(m) is None]
        if absent:
            print(f"WARNING: {sample} has no value for: {', '.join(absent)}", file=sys.stderr)

    qc_df = pd.DataFrame([{m: qc[s].get(m) for m in metric_names} for s in samples])
    flags = pd.DataFrame(
        [
            {
                m: check_qc(float(v), thresholds[m])[1] if isinstance(v, (int, float)) else ""
                for m, v in ((m, qc[s].get(m)) for m in metric_names)
            }
            for s in samples
        ]
    )
    has_thresholds = any(thresholds[m] for m in metric_names)

    all_df = pd.concat([info_df, qc_df], axis=1)
    if has_thresholds:
        failed = flags.apply(lambda row: [m for m in metric_names if row[m]], axis=1)
        all_df["QC Status"] = ["FAIL" if f else "PASS" for f in failed]
        all_df["QC Flags"] = ["; ".join(f) for f in failed]

    threshold_df = pd.DataFrame(
        {
            "Metric": metric_names,
            "Range": [check_qc(0.0, thresholds[m])[0] if thresholds[m] else "" for m in metric_names],
            "Threshold": [json.dumps(thresholds[m]) if thresholds[m] else "report only" for m in metric_names],
        }
    )

    qc_file = outdir / f"{args.batch}_QC.xlsx"
    with pd.ExcelWriter(qc_file, engine="openpyxl") as writer:
        all_df.to_excel(writer, sheet_name="All QC", index=False)
        threshold_df.to_excel(writer, sheet_name="QC Thresholds", index=False)

        ws = writer.sheets["All QC"]
        ws.freeze_panes = ws.cell(row=2, column=info_df.columns.get_loc(id_col) + 2)
        offset = len(info_df.columns)
        for col_idx, metric in enumerate(metric_names, start=offset + 1):
            for row_idx, sample_flag in enumerate(flags[metric], start=2):
                if sample_flag:
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.fill = FLAG_FILL
                    cell.font = FLAG_FONT
        if has_thresholds:
            status_col = all_df.columns.get_loc("QC Status") + 1
            for row_idx in range(2, len(samples) + 2):
                cell = ws.cell(row=row_idx, column=status_col)
                if cell.value == "FAIL":
                    cell.fill = FLAG_FILL
                    cell.font = FLAG_FONT
        for sheet in writer.sheets.values():
            for cell in sheet[1]:
                cell.font = HEADER_FONT
            autosize(sheet)
    print(f"Wrote {qc_file}")

    if args.no_genoox:
        return
    if lab_df is None:
        print("No wet lab QC spreadsheet (--qc-spreadsheet); not writing the Genoox workbook", file=sys.stderr)
        return

    def metric(sample, name):
        return qc[sample].get(name)

    sss_df = pd.DataFrame(
        {
            "Library": samples,
            "Total Bases": [metric(s, TOTAL_BASES) for s in samples],
            "Percent Q30 (R1)": [metric(s, Q30_R1) for s in samples],
            "Percent Q30 (R2)": [metric(s, Q30_R2) for s in samples],
        }
    )
    fcs_df = pd.DataFrame(
        {
            "Sample": samples,
            "contaminationestimate": [
                "{:.2f}%".format(float(metric(s, CONTAMINATION) or 0) * 100) for s in samples
            ],
        }
    )

    genoox_file = outdir / f"{args.batch}_Genoox.xlsx"
    with pd.ExcelWriter(genoox_file, engine="openpyxl") as writer:
        lab_df.to_excel(writer, sheet_name="QC Metrics - qPCR", index=False)
        sss_df.to_excel(writer, sheet_name="Single Sample Stats", index=False, float_format="%.2f")
        fcs_df.to_excel(writer, sheet_name="Final Coverage Stats - TCP", index=False)
        for sheet in writer.sheets.values():
            for cell in sheet[1]:
                cell.font = GENOOX_HEADER_FONT
                cell.alignment = GENOOX_HEADER_ALIGNMENT
                cell.border = GENOOX_HEADER_BORDER
    print(f"Wrote {genoox_file}")


if __name__ == "__main__":
    main()
