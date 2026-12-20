#!/usr/bin/env python3
"""Stub tests for every kind of captureqc input.

Each case runs the pipeline in stub mode with -profile test_inputs, which
stops after GATHER_ALIGNMENT_SAMPLES (no alignment or analysis). The runner
then checks:

  * how PREPARE_INPUT routed each sample (summary_analysis_samples.csv,
    alignment_samples.csv, demux_samples.csv),
  * which samples GATHER_ALIGNMENT_SAMPLES emitted for alignment,
  * what was published under <outdir>/demux_fastq/STUB/, and
  * for the error cases, that the run fails with the expected message.

Run from anywhere; the pipeline is always launched from the repo root because
the test sheets use repo-relative paths.

    assets/stub/inputs/run_input_tests.py                 # all cases
    assets/stub/inputs/run_input_tests.py onboard reads   # cases whose name contains a word
    assets/stub/inputs/run_input_tests.py --list
    assets/stub/inputs/run_input_tests.py -c local.config # extra config, e.g. PATH to scripts

Off compute1 (no containers), pass a config that puts the pipeline's scripts
on the PATH, e.g.:

    process.beforeScript = "export PATH=<repo>/cle-mopath-nflib/bin:<repo>/bin:$PATH PYTHONPATH=<repo>/cle-mopath-nflib/bin"
"""

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SHEETS = "assets/stub/inputs/sheets"
ONBOARD = "assets/stub/inputs/onboard_runs"
A, B = "CQ-STUB-1", "CQ-STUB-2"
BOTH = {A, B}

# expect keys:
#   summary / align / demux : ids expected in each PREPARE_INPUT routing CSV (missing file == empty);
#                             samples waiting for demux are listed in align as well as demux
#   gathered                : ids GATHER_ALIGNMENT_SAMPLES emits for alignment
#   published               : paths that must exist under <outdir>/demux_fastq/STUB
#                             (None = the demux_fastq folder must not be created)
#   demux_rows              : optional; number of rows expected in demux_samples.csv
#   error                   : the run must fail and its output contain this text
CASES = [
    dict(name="dragen_path", sheet="dragen_path.csv",
         about="existing DRAGEN output: analysis only, no alignment",
         expect=dict(summary=BOTH, align=set(), demux=set(), gathered=set(), published=None)),
    dict(name="dragen_path_realign", sheet="dragen_path.csv", args=["--realign"],
         about="existing DRAGEN output with --realign: realign from the CRAM in dragen_path",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="cram", sheet="cram.csv",
         about="CRAM input",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="bam", sheet="bam.csv",
         about="BAM input",
         expect=dict(summary=set(), align={A}, demux=set(), gathered={A}, published=None)),
    dict(name="reads", sheet="reads.csv",
         about="read1/read2 FASTQ pairs",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="reads_xlsx", sheet="reads.xlsx",
         about="read1/read2 FASTQ pairs in an Excel sheet",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="fastq_list", sheet="fastq_list.csv",
         about="DRAGEN fastq_list.csv (paths relative to the list)",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="multi_fastq_list", sheet="multi_fastq_list.csv",
         about="two fastq_list.csv files per sample",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="demux_path", sheet="demux_path.csv",
         about="folder of already-demultiplexed FASTQs",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH, published=None)),
    dict(name="dragen_demux", sheet="dragen_demux.csv", args=["--run_demux"],
         about="run folder + lanes + index in the sheet: DRAGEN demux",
         expect=dict(summary=set(), align=BOTH, demux=BOTH, gathered=BOTH,
                     published=["STUB_22GLYYLT3", "STUB.fastq_list.csv"])),
    dict(name="lab_demux_sheet", sheet="22GLYYLT3_20240119_lab_demux_sheet.csv",
         args=["--illumina_rundir", "assets/stub/demux_fastq", "--run_demux", "--require_patient_sex", "false"],
         about="lab demux sheet + --illumina_rundir: DRAGEN demux, other assays dropped",
         expect=dict(summary=set(), align=BOTH, demux=BOTH, gathered=BOTH,
                     published=["STUB_22GLYYLT3", "STUB.fastq_list.csv"])),
    dict(name="lab_demux_sheet_project", sheet="22GLYYLT3_20240119_lab_demux_sheet_project.csv",
         args=["--illumina_rundir", "assets/stub/demux_fastq", "--run_demux", "--require_patient_sex", "false",
               "--assay", "CaptureQC_Validation"],
         about="lab demux sheet with --assay CaptureQC_Validation: only that Sample_Project is kept",
         expect=dict(summary=set(), align={A}, demux={A}, gathered={A},
                     published=["STUB_22GLYYLT3", "STUB.fastq_list.csv"])),
    dict(name="dragen_demux_lane_groups", sheet="dragen_demux_lane_groups.csv", args=["--run_demux"],
         about="one sample on two rows of a flowcell (different lanes and indexes): both rows kept",
         expect=dict(summary=set(), align=BOTH, demux=BOTH, demux_rows=3, gathered=BOTH,
                     published=["STUB_22GLYYLT3", "STUB.fastq_list.csv"])),
    dict(name="onboard", sheet="onboard.csv",
         args=["--illumina_rundir", f"{ONBOARD}/20260102_LH00000_0002_B22ONBRD02"],
         about="onboard FASTQs: one run folder from the sheet, one from --illumina_rundir",
         expect=dict(summary=set(), align=BOTH, demux=set(), gathered=BOTH,
                     published=["STUB_22ONBRD01/Reports/RunParameters.xml",
                                "STUB_22ONBRD01/Reports/fastq_list.csv",
                                "STUB_22ONBRD02/Reports/RunParameters.xml",
                                "STUB_22ONBRD02/Reports/fastq_list.csv"])),
    dict(name="onboard_and_dragen_demux", sheet="onboard_and_dragen_demux.csv", args=["--run_demux"],
         about="one sample found onboard, the other DRAGEN-demuxed from a second flowcell",
         expect=dict(summary=set(), align=BOTH, demux={B}, gathered=BOTH,
                     published=["STUB_22ONBRD01/Reports/RunParameters.xml",
                                "STUB_22GLYYLT3", "STUB.fastq_list.csv"])),
    dict(name="error_read1_only", sheet="error_read1_only.csv",
         about="read1 without read2",
         expect=dict(error="only read1 was given")),
    dict(name="error_missing_cram", sheet="error_missing_cram.csv",
         about="CRAM that does not exist",
         expect=dict(error="cram file not found")),
    dict(name="error_missing_run_directory", sheet="error_missing_run_directory.csv",
         about="run folder that does not exist",
         expect=dict(error="A22MISSING")),
    dict(name="error_demux_not_allowed", sheet="dragen_demux.csv",
         about="samples need DRAGEN demux but --run_demux is off",
         expect=dict(error="run_demux")),
    dict(name="error_duplicate_dragen_path", sheet="error_duplicate_dragen_path.csv",
         about="one id with two dragen_paths",
         expect=dict(error="has a dragen_path and 1 other row(s)")),
    dict(name="error_dragen_path_and_reads", sheet="error_dragen_path_and_reads.csv",
         about="one id with a dragen_path and a row of reads",
         expect=dict(error="has a dragen_path and 1 other row(s)")),
    dict(name="error_conflicting_sex", sheet="error_conflicting_sex.csv",
         about="rows for one id disagree on sex",
         expect=dict(error="has different sex values")),
    dict(name="error_demux_lane_index_conflict", sheet="error_demux_lane_index_conflict.csv", args=["--run_demux"],
         about="one sample with two indexes in the same lane",
         expect=dict(error="has different indexes in flowcell 22GLYYLT3 lane 3")),
    dict(name="error_demux_index_clash", sheet="error_demux_index_clash.csv", args=["--run_demux"],
         about="two samples share an index in the same lane",
         expect=dict(error="share index TAATGTGTCT-GTAAGGCATA in flowcell 22GLYYLT3 lane 4")),
    dict(name="error_fastq_list_no_match", sheet="error_fastq_list_no_match.csv",
         about="fastq_list.csv has no row for the sample",
         expect=dict(error="have RGSM 'NOT-IN-LIST'")),
]


def count_rows(path):
    if not path or not Path(path).exists():
        return 0
    with open(path, newline="") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def read_ids(path):
    if not path or not Path(path).exists():
        return set()
    with open(path, newline="") as fh:
        return {row["id"] for row in csv.DictReader(fh) if row.get("id")}


def task_workdir(run_name, process_suffix):
    out = subprocess.run(["nextflow", "log", run_name, "-f", "name,workdir"],
                         cwd=REPO, capture_output=True, text=True).stdout
    for line in out.splitlines():
        name, _, workdir = line.partition("\t")
        if process_suffix in name:
            return Path(workdir.strip())
    return None


def gathered_ids(output):
    ids = set()
    for block in output.split("[DUMP: gather_alignment_samples:ch_alignment_samples]")[1:]:
        m = re.search(r'"id":\s*"([^"]+)"', block)
        if m:
            ids.add(m.group(1))
    return ids


def run_case(case, base, extra):
    outdir = base / case["name"] / "out"
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    log = base / case["name"] / "nextflow.log"
    profile = "test_inputs" + (f",{extra.profile}" if extra.profile else "")
    cmd = ["nextflow", "-log", str(log), "run", "main.nf", "-stub", "-profile", profile,
           "-ansi-log", "false", "-w", str(base / "work"),
           "-dump-channels", "gather_alignment_samples:ch_alignment_samples",
           "--input", f"{SHEETS}/{case['sheet']}", "--outdir", str(outdir)]
    for c in extra.config or []:
        cmd[3:3] = ["-c", str(Path(c).resolve())]
    cmd += case.get("args", [])
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    output = proc.stdout + proc.stderr
    (base / case["name"] / "output.txt").write_text(" ".join(cmd) + "\n\n" + output)

    exp, problems = case["expect"], []
    if "error" in exp:
        if proc.returncode == 0:
            problems.append("run succeeded but should have failed")
        if exp["error"] not in output:
            problems.append(f"expected error text not found: {exp['error']!r}")
        return problems

    if proc.returncode != 0:
        err = [l for l in output.splitlines() if "ERROR" in l or l.startswith("  ")][:6]
        return [f"run failed (exit {proc.returncode})"] + err

    m = re.search(r"Launching `[^`]+` \[([a-z_]+)\]", output)
    workdir = task_workdir(m.group(1), ":PREPARE_INPUT") if m else None
    if not workdir:
        return ["could not find the PREPARE_INPUT task folder"]
    for key, fname in (("summary", "summary_analysis_samples.csv"),
                       ("align", "alignment_samples.csv"),
                       ("demux", "demux_samples.csv")):
        got = read_ids(workdir / fname)
        if got != exp[key]:
            problems.append(f"{fname}: expected {sorted(exp[key])}, got {sorted(got)}")

    if "demux_rows" in exp:
        n = count_rows(workdir / "demux_samples.csv")
        if n != exp["demux_rows"]:
            problems.append(f"demux_samples.csv: expected {exp['demux_rows']} rows, got {n}")

    got = gathered_ids(output)
    if got != exp["gathered"]:
        problems.append(f"gathered for alignment: expected {sorted(exp['gathered'])}, got {sorted(got)}")

    demux_root = outdir / "demux_fastq"
    if exp["published"] is None:
        if demux_root.exists():
            problems.append(f"{demux_root.name}/ was created but nothing should be published")
    else:
        for rel in exp["published"]:
            if not (demux_root / "STUB" / rel).exists():
                problems.append(f"not published: demux_fastq/STUB/{rel}")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("filter", nargs="*", help="run only cases whose name contains one of these words")
    ap.add_argument("-c", "--config", action="append", help="extra Nextflow config (repeatable)")
    ap.add_argument("-p", "--profile", help="extra profile(s) to add after test_inputs")
    ap.add_argument("--base", help="folder for work/ and per-case output (default: a new temp folder)")
    ap.add_argument("--list", action="store_true", help="list the cases and exit")
    args = ap.parse_args()

    cases = [c for c in CASES if not args.filter or any(f in c["name"] for f in args.filter)]
    if args.list:
        for c in cases:
            print(f"{c['name']:30s} {c['about']}")
        return 0
    if not cases:
        print("no cases match", args.filter)
        return 2

    base = Path(args.base or tempfile.mkdtemp(prefix="captureqc_input_tests_")).resolve()
    base.mkdir(parents=True, exist_ok=True)
    print(f"Output in {base}\n")
    failed = []
    for case in cases:
        start = time.time()
        problems = run_case(case, base, args)
        status = "FAIL" if problems else "pass"
        print(f"{status}  {case['name']:30s} {time.time() - start:5.0f}s")
        for p in problems:
            print(f"        {p}")
        if problems:
            failed.append(case["name"])
    print(f"\n{len(cases) - len(failed)}/{len(cases)} passed")
    if failed:
        print("Failed: " + ", ".join(failed) + f"\nFull output: {base}/<case>/output.txt")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
