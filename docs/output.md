# dhslab/cle-captureqc: Output

## Introduction

This page describes the files the pipeline writes. All paths are relative to `--outdir`, except the demultiplexed FASTQs, which go under `--demux_outdir`.

## Pipeline overview

- [Demultiplex samples (optional)](#demultiplex-samples-optional)
- [Alignment](#alignment)
- [Per-sample QC](#per-sample-qc)
- [Batch QC workbooks](#batch-qc-workbooks)
- [Upload to Genoox](#upload-to-genoox)
- [MultiQC](#multiqc)
- [Pipeline information](#pipeline-information)

### Demultiplex samples (optional)

> [!NOTE]
> Demultiplexing is optional. Samples that already have FASTQs, a fastq_list, a CRAM/BAM or DRAGEN output need none; see [usage.md](usage.md#demultiplexing).

FASTQs are collected from the instrument's onboard demultiplexing where they exist, and made with DRAGEN BCL conversion (`--run_demux true`) for the other samples. Both are saved under `--demux_outdir`, in a folder per batch. Nothing is written there unless FASTQs were collected or demultiplexed.

<details markdown="1">
<summary>Output files</summary>

- `<demux_outdir>/<batch_name>/<batch_name>_<flowcell>/`: one folder per flowcell.
  - `*.fastq.gz`: the sample FASTQs.
  - `Reports/`: the BCLConvert or DRAGEN reports, including `fastq_list.csv`, `Demultiplex_Stats.csv` and, where present, `RunInfo.xml`, `RunParameters.xml` and `SampleSheet.csv`.
  - For DRAGEN demultiplexing, also `Logs/`, `dragen.time_metrics.csv` and `dragen-replay.json`.
- `dragen_demux_reports_<flowcell>/`: a copy of the DRAGEN demultiplexing reports.

</details>

### Alignment

Samples aligned in this run have their DRAGEN output in their sample folder. Samples given by `dragen_path` are not copied.

<details markdown="1">
<summary>Output files</summary>

- `<sample id>/`
  - `<id>.cram`, `<id>.cram.crai`: the alignment.
  - `<id>.hard-filtered.vcf.gz` and other DRAGEN small-variant files.
  - `<id>.*_metrics.csv`: DRAGEN mapping, UMI and target-coverage metrics.
  - DRAGEN logs, `*-replay.json` and `*.time_metrics.csv`.

</details>

### Per-sample QC

<details markdown="1">
<summary>Output files</summary>

- `<sample id>/`
  - `<id>.coverage_report.tsv`: coverage over the capture targets at each `--coverage_qc_levels` depth.
  - `<id>.haplotect.txt`, `<id>.haplotect_loci.txt`: Haplotect contamination estimate and the informative loci.
  - `<id>.qc_metrics.json`: the DRAGEN, coverage and Haplotect metrics for the sample, used for the batch workbook.

</details>

### Batch QC workbooks

<details markdown="1">
<summary>Output files</summary>

- `<batch>_QC.xlsx`
  - `All QC`: one row per sample, in input-sheet order. The sample information columns, then the wet-lab columns from `--qc_spreadsheet` (if given), then the metrics in `assets/data/assay_qc_parameters.config`. Values outside their threshold are highlighted in red and the sample's QC status is reported.
  - `QC Thresholds`: the thresholds used.
- `<batch>_Genoox.xlsx`, only with `--qc_spreadsheet`:
  - `QC Metrics - qPCR`: the batch's rows from the wet-lab spreadsheet, unchanged;
  - `Single Sample Stats`: total bases, Q30 R1/R2 and contamination;
  - `Final Coverage Stats - TCP`: target coverage.

</details>

### Upload to Genoox

Only with `--aws_s3_upload`; see [usage.md](usage.md#upload-to-genoox-s3).

<details markdown="1">
<summary>Output files</summary>

- `pipeline_info/<label>.s3_manifest.txt`: listing of the S3 destination after the upload, ending with `done.txt`.

</details>

### MultiQC

<details markdown="1">
<summary>Output files</summary>

- `multiqc/`
  - `multiqc_report.html`: software versions, parameters and methods text for the run.
  - `multiqc_data/`, `multiqc_plots/`.

</details>

### Pipeline information

<details markdown="1">
<summary>Output files</summary>

- `pipeline_info/`
  - Nextflow reports: `execution_report_*.html`, `execution_timeline_*.html`, `execution_trace_*.txt`, `pipeline_dag_*.html`.
  - `pipeline_params.json`: the parameters used.
  - `DRAGEN_usage.tsv`: DRAGEN usage for each aligned sample.
  - `cle-captureqc_software_mqc_versions.yml`: software versions.
  - `pipeline_report.html`/`.txt`, only with `--email`/`--email_on_fail`.

</details>
