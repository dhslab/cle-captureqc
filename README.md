# dhslab/cle-captureqc

[![GitHub Actions Linting Status](https://github.com/dhslab/cle-captureqc/actions/workflows/linting.yml/badge.svg)](https://github.com/dhslab/cle-captureqc/actions/workflows/linting.yml)

[![Nextflow](https://img.shields.io/badge/nextflow%20DSL2-%E2%89%A525.04.0-23aa62.svg)](https://www.nextflow.io/)
[![run with docker](https://img.shields.io/badge/run%20with-docker-0db7ed?labelColor=000000&logo=docker)](https://www.docker.com/)
[![run with apptainer](https://img.shields.io/badge/run%20with-apptainer-1d355c.svg?labelColor=000000)](https://apptainer.org/)

## Introduction

**dhslab/cle-captureqc** is the Nextflow pipeline for sequencing QC of capture libraries (the SOMA panel by default). It aligns each sample with the [Illumina DRAGEN Bio-IT Platform](https://support.illumina.com/sequencing/sequencing_software/dragen-bio-it-platform.html) (4.3.6), measures coverage over the capture targets and contamination (Haplotect), and writes a batch QC workbook. When the wet lab's QC spreadsheet is given, it also writes a Genoox workbook and can upload it, with the sample FASTQs, to the Genoox S3 bucket.

There is no variant analysis or clinical report: DRAGEN runs with SV, CNV, MSI, TMB, mutational signatures and virus detection turned off.

## Pipeline summary

1. **Parse the input sheet** (`--input`, CSV/TSV/XLSX). Patient sex can be filled in from the accession log (`--sample_info`). Each sample is sent to the right entry point based on its columns.
2. **Demultiplex** (optional). For samples with a run folder (a `run_directory` column in the sheet, or `--illumina_rundir`), uses the FASTQs from the instrument's onboard demultiplexing where they exist, and runs DRAGEN BCL conversion (`--run_demux true`) for the other samples. One batch can combine several flowcells.
3. **Align** with DRAGEN over the capture targets (UMI-aware).
4. **QC each sample:** coverage over the targets, Haplotect contamination, and the DRAGEN, coverage and Haplotect metrics collected into one JSON per sample.
5. **Batch QC report:**
   - `<batch>_QC.xlsx`: one row per sample, with metrics outside the assay thresholds highlighted;
   - `<batch>_Genoox.xlsx`, when the wet-lab QC spreadsheet (`--qc_spreadsheet`) is given;
   - optionally, upload of the FASTQs and the Genoox workbook to S3 (`--aws_s3_upload`).

The shared modules and Python tools come from the [`cle-mopath-nflib`](https://github.com/dhslab/cle-mopath-nflib) git submodule and its containers (`docker-mopathtools`, `docker-vep113`). A tagged release also tags the nflib commit and both images `captureqc-<tag>` and pins the release to them; see [Releases](docs/usage.md#releases).

## Quick start

Needs Nextflow 25.04 or later. Clone with the submodule:

```bash
git clone --recurse-submodules git@github.com:dhslab/cle-captureqc.git
# or, in an existing clone:
git submodule update --init
```

The capture targets, Haplotect sites and QC thresholds are the defaults in `nextflow.config` and `assets/data/`, so no assay profile is needed.

Full run on RIS Compute2 (Slurm + Apptainer), from a demultiplexing sheet and run folder, with the wet-lab QC sheet:

```bash
nextflow run main.nf \
  -profile ris2 \
  --input demux_sheet.csv \
  --illumina_rundir <RUN FOLDER> \
  --run_demux true \
  --demux_outdir <DEMUX DIR> \
  --qc_spreadsheet <yyyymmdd>_QCMetrics_SOMA-Exome-cGS.xlsx \
  --batch_name 20261220_CaptureQC \
  --outdir <OUTDIR>
```

QC only, from existing DRAGEN output (a `dragen_path` column in the sheet):

```bash
nextflow run main.nf \
  -profile ris2 \
  --input analysis_mastersheet.csv \
  --qc_spreadsheet <QC SHEET.xlsx> \
  --outdir <OUTDIR>
```

Add `--aws_s3_upload` to send the FASTQs and the Genoox workbook to Genoox.

On Compute1 (LSF), use `ris` plus one of `dragen3` … `dragen6` in place of `ris2`.

See [docs/usage.md](docs/usage.md) for:
- input sheet formats and every entry point, including `--realign`;
- the wet-lab QC spreadsheet and the S3 upload;
- profiles, parameters and releases.

To check input handling after a change, run the stub input tests (one case per input type; no references or DRAGEN needed):

```bash
python3 assets/stub/inputs/run_input_tests.py --profile docker
```

See [assets/stub/inputs/README.md](assets/stub/inputs/README.md).

> [!WARNING]
> Give pipeline parameters on the command line or with `-params-file`. Use `-c` config files only for resources and infrastructure, not parameters.

## Pipeline output

- `<OUTDIR>/<batch>_QC.xlsx` and, with `--qc_spreadsheet`, `<OUTDIR>/<batch>_Genoox.xlsx`;
- `<OUTDIR>/<sample id>/`: the DRAGEN output (when aligned in this run), coverage, Haplotect and `<id>.qc_metrics.json`;
- `<OUTDIR>/pipeline_info/`: run reports, DRAGEN usage and, after an upload, the S3 manifest.

See [docs/output.md](docs/output.md).

## Documentation

| Page | Contents |
|---|---|
| [docs/usage.md](docs/usage.md) | Inputs, QC spreadsheet, S3 upload, profiles, parameters, releases |
| [assets/stub/inputs/README.md](assets/stub/inputs/README.md) | Stub tests for every input type |
| [docs/output.md](docs/output.md) | Output files |
| [CHANGELOG.md](CHANGELOG.md) | Changes by version |
| [`nextflow_schema.json`](nextflow_schema.json) | All parameters with descriptions and defaults (`nextflow run main.nf --help`) |

## Credits

dhslab/cle-captureqc was originally written by David Spencer.

## Contributions and Support

To contribute, see the [contributing guidelines](.github/CONTRIBUTING.md).

## Citations

References for the tools the pipeline uses are listed in [`CITATIONS.md`](CITATIONS.md).

This pipeline uses code and infrastructure developed and maintained by the [nf-core](https://nf-co.re) community, reused here under the [MIT license](https://github.com/nf-core/tools/blob/main/LICENSE):

> **The nf-core framework for community-curated bioinformatics pipelines.**
>
> Philip Ewels, Alexander Peltzer, Sven Fillinger, Harshil Patel, Johannes Alneberg, Andreas Wilm, Maxime Ulysse Garcia, Paolo Di Tommaso & Sven Nahnsen.
>
> _Nat Biotechnol._ 2020 Feb 13. doi: [10.1038/s41587-020-0439-x](https://dx.doi.org/10.1038/s41587-020-0439-x).
