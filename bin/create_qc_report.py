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
                       'Final Coverage Stats - TCP'.

The sample information comes from the 'QC Metrics' sheet of the lab sample
spreadsheet (--qc-spreadsheet, matched on 'SAMPLE ID') if given, otherwise
from the sample metadata CSV made by PARSE_INPUT_SAMPLESHEET (--metadata,
matched on 'id').

Thresholds follow the cle-mopath-nflib format: null (report only), [min] or
[min, max], and are checked with pymopath.report.check_qc.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from pymopath.report import check_qc

__version__ = "1.0.0"

QC_SUFFIX = ".qc_metrics.json"

# metrics used for the Genoox workbook (names from collect_qc.py)
TOTAL_BASES = "MAPPING/ALIGNING SUMMARY: Total bases"
Q30_R1 = "MAPPING/ALIGNING SUMMARY: Q30 bases R1 (%)"
Q30_R2 = "MAPPING/ALIGNING SUMMARY: Q30 bases R2 (%)"
CONTAMINATION = "HAPLOTECT: contamination_fraction"

FLAG_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
FLAG_FONT = Font(color="9C0006")
HEADER_FONT = Font(bold=True)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-q", "--qc-json", nargs="+", required=True, help="Per-sample <id>.qc_metrics.json files from collect_qc.py")
    parser.add_argument("-p", "--qc-parameters", required=True, help="Assay QC parameters JSON (params.assay_qc_parameters)")
    parser.add_argument("-b", "--batch", required=True, help="Batch name, used for the output file names")
    parser.add_argument("-m", "--metadata", help="Sample metadata CSV from PARSE_INPUT_SAMPLESHEET (column 'id')")
    parser.add_argument("-s", "--qc-spreadsheet", help="Lab sample spreadsheet (xlsx) with a 'QC Metrics' sheet (column 'SAMPLE ID')")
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


def read_sample_info(metadata, qc_spreadsheet):
    """(sample information table, name of its sample id column)"""
    if qc_spreadsheet:
        df = pd.read_excel(qc_spreadsheet, sheet_name="QC Metrics")
        id_col = "SAMPLE ID"
        if id_col not in df.columns:
            sys.exit(f"No '{id_col}' column in the 'QC Metrics' sheet of {qc_spreadsheet}")
    elif metadata:
        df = pd.read_csv(metadata, dtype=str)
        id_col = "id"
        if id_col not in df.columns:
            sys.exit(f"No '{id_col}' column in {metadata}")
    else:
        return None, None
    df = df.dropna(subset=[id_col]).copy()
    df[id_col] = df[id_col].astype(str).str.replace(r"\s+", "", regex=True)
    if df[id_col].duplicated().any():
        sys.exit(f"Duplicate sample ids in sample information: {sorted(df[id_col][df[id_col].duplicated()].unique())}")
    return df.reset_index(drop=True), id_col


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
    info_df, id_col = read_sample_info(args.metadata, args.qc_spreadsheet)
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
        info_df.to_excel(writer, sheet_name="QC Metrics - qPCR", index=False)
        sss_df.to_excel(writer, sheet_name="Single Sample Stats", index=False, float_format="%.2f")
        fcs_df.to_excel(writer, sheet_name="Final Coverage Stats - TCP", index=False)
    print(f"Wrote {genoox_file}")


if __name__ == "__main__":
    main()
