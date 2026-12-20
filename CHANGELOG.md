# dhslab/cle-captureqc: Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## dev - unreleased

First Nextflow version of the capture QC pipeline (replaces `Soma.wdl`).

### `Added`

- Capture QC workflow: DRAGEN alignment over the SOMA targets, coverage,
  Haplotect, per-sample QC metrics and the batch `<batch>_QC.xlsx`.
- `--qc_spreadsheet`: the wet-lab QC workbook (`QC Metrics` sheet,
  `SAMPLE ID` column). Its rows for the batch are added to the QC workbook
  and copied to `<batch>_Genoox.xlsx`, which is only made when it is given.
- `--aws_s3_upload`: upload of the FASTQs and the Genoox workbook to the
  Genoox S3 bucket, ending with `done.txt`; refuses to overwrite a finished
  batch.
- `--realign`: realign `dragen_path` samples from the CRAM/BAM in that folder.
- `--run_analysis false`: stop after alignment, with no QC workbooks.
- `--assay_procedure_name`: regex for the `Procedure` column of
  `--sample_info`.
- Stub input tests (`-profile test_inputs`, 25 cases) in
  `assets/stub/inputs/`, as in cle-chromoseq and cle-gatewayseq.
- Release workflow that tags the pinned `cle-mopath-nflib` commit and its
  container images `captureqc-<tag>` and pins the release to them
  (`conf/mopath_release.config`).

### `Changed`

- Updated `cle-mopath-nflib` (from `cf1189f` to `624174a`) and rewrote the
  input handling to match cle-chromoseq:
  - `PREPARE_INPUT` replaces `PARSE_INPUT_SAMPLESHEET` and
    `COLLECT_ONBOARD_DEMUX`; XLSX input sheets are converted first;
  - run folders come from the sheet's `run_directory` column as well as
    `--illumina_rundir`, so one batch can combine several flowcells;
  - onboard FASTQs are published by `PUBLISH_DEMUX_PATH` to
    `<demux_outdir>/<batch>/<batch>_<flowcell>/`;
  - missing or inconsistent inputs stop the run at the start instead of
    dropping the sample.
- `--assay` (`CaptureQC`) is now the plain `Sample_Project` name (exact,
  case-insensitive) used to pick lab demux-sheet rows and the onboard
  BCLConvert folder, not a regex.
- The run stops at the start if `--targets_bed` is unset, if `--refdir` is
  unset with `--run_alignment`, or if a non-`/staging` `--intermediate_dir`
  doesn't exist.
- The DRAGEN alignment process is now named `DRAGEN_ALIGNMENT` in
  `conf/modules.config`.
- From nflib: with UMIs on, DRAGEN no longer marks duplicates.
- README, usage and output docs written for the pipeline.
