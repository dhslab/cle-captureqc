# dhslab/cle-captureqc: Usage

- [Setup](#setup)
- [Running the pipeline](#running-the-pipeline)
- [Input sheet](#input-sheet)
  - [Entry points](#entry-points)
  - [Realigning existing samples](#realigning-existing-samples)
  - [Patient information and sample naming](#patient-information-and-sample-naming)
  - [Demultiplexing](#demultiplexing)
- [Wet-lab QC spreadsheet](#wet-lab-qc-spreadsheet)
- [Upload to Genoox (S3)](#upload-to-genoox-s3)
- [Profiles](#profiles)
- [Parameters](#parameters)
- [Releases](#releases)
- [Nextflow tips](#nextflow-tips)

## Setup

The pipeline needs the `cle-mopath-nflib` submodule. It holds most modules, the Python tools and the container settings (`cle-mopath-nflib/conf/mopath.config`). Tagged releases override the containers with `conf/mopath_release.config` (see [Releases](#releases)).

```bash
git clone --recurse-submodules git@github.com:dhslab/cle-captureqc.git
git submodule update --init      # in an existing clone, or after switching branches
```

> [!WARNING]
> If the submodule is missing, the run stops at startup because `cle-mopath-nflib/conf/mopath.config` cannot be loaded. Check out the submodule before running.

The pipeline needs **Nextflow 25.04 or later**. It is written in Nextflow's strict syntax and validates parameters with the `nf-schema` plugin.

> [!NOTE]
> Run with Nextflow's default config parser. With `NXF_SYNTAX_PARSER=v2` (strict config syntax), Nextflow 25.10 ignores parameters that an included config file sets when `nextflow.config` already sets them, so the `dhslab` and test profiles would keep the production paths.

### AWS secrets

These are needed only for the AWS DRAGEN profiles (`dragenaws`, `dhslabaws`). Set them with `nextflow secrets set`. The S3 upload doesn't use them (see [Upload to Genoox](#upload-to-genoox-s3)).

| Secret | Used for |
|---|---|
| `AWS_ACCESS_KEY`, `AWS_SECRET_KEY` | AWS compute |
| `AWS_DRAGEN_USER`, `AWS_DRAGEN_PASSWORD` | DRAGEN license server on AWS |

## Running the pipeline

```bash
nextflow run main.nf \
  -profile <compute profile> \
  --input <sheet.csv|tsv|xlsx> \
  --qc_spreadsheet <wet-lab QC sheet.xlsx> \
  --batch_name <batch> \
  --outdir <OUTDIR>
```

- The capture targets, Haplotect sites and QC thresholds are the defaults in `nextflow.config` and `assets/data/`; there is no separate assay profile.
- If `--batch_name` is not given, it defaults to `<yyyyMMdd>_CaptureQC`. It names the demultiplexing folder, the QC workbooks and the S3 folder.
- Nextflow creates `work/` (intermediate files), `.nextflow.log` and `<OUTDIR>/`.

## Input sheet

`--input` takes a CSV, TSV or XLSX file with one row per sample (per flowcell for demultiplexing). Columns the pipeline doesn't recognise are dropped.

| Column | Description |
|---|---|
| `id` | Sample ID. MGI samplesheets may use `Content_Desc` instead. Whitespace is replaced with `_`. |
| `sex` | `male`/`female` (or `m`/`f`). Optional by default; required for every sample with `--require_patient_sex true`. Can come from `--sample_info`. |
| `mrn`, `accession`, `dob`, `specimen`, `exception` | Optional; carried in the sample metadata. Can come from `--sample_info`. |
| `dragen_path` | Existing DRAGEN output folder → **QC only**, or realigned from the CRAM in that folder with `--realign`. |
| `read1`, `read2` | Paired FASTQ files → align. |
| `fastq_list`, `fastq_id` | DRAGEN `fastq_list.csv` → align. Use `fastq_id` when the sample's RGSM in the list differs from `id`. Relative read paths in the list are taken relative to the list's own folder. |
| `demux_path` | Folder of demultiplexed FASTQs → align. |
| `bam` / `cram` | Existing alignment → re-align. |
| `flowcell`, `run_directory`, `lanes`, `index` | Demultiplex from BCL (see [Demultiplexing](#demultiplexing)). MGI headers `Flowcell ID`, `Lane`, `Index` are renamed automatically. |

The sample IDs must match the `SAMPLE ID` column of the wet-lab QC spreadsheet, if one is given.

### Entry points

The parser splits the sheet into three groups:

1. **QC only.** Rows with `dragen_path` skip alignment. The folder must hold the DRAGEN `*.cram` (and `.crai`) and metrics CSVs. With `--realign`, these rows are realigned instead.
2. **Alignment.** Rows with any of `read1`/`read2`, `fastq_list`, `demux_path`, `bam`, `cram` or `index`. These are aligned with DRAGEN (`--run_alignment true`, the default) and then QC'd.
3. **Demultiplexing.** Rows with `flowcell` and `run_directory`. Their FASTQs feed into alignment.

`--run_alignment false` or `--run_analysis false` turns off a stage for the whole run. With `--run_analysis false`, no QC workbooks are made.

The run stops at the start, naming the sample, if the sheet is inconsistent or an alignment input is incomplete:
- a sample id appears on more than one row with conflicting details (for example, two `dragen_path`s, a `dragen_path` together with reads, or two different `sex` values);
- two demultiplexing rows for a lane conflict (two indexes for one sample in a lane, or one index shared by two samples in a lane);
- only one of `read1`/`read2` is given;
- a `read1`/`read2`, `cram`, `bam` or `fastq_list` file doesn't exist, or a read file listed in a `fastq_list` doesn't exist;
- a `fastq_list` has no rows whose RGSM is the sample's `id` (or `fastq_id`).

A sample may have several demultiplexing rows, for example one per lane group of a flowcell; all of them are kept. A demultiplexed sample with no reads (for example, a wrong index) gives a warning instead of stopping the run, and the other samples carry on.

### Realigning existing samples

`--realign` realigns samples given by `dragen_path` instead of only re-running QC on their DRAGEN output. For each sample, the pipeline uses the alignment file in `dragen_path`, in this order:
1. `<id>.cram`;
2. the only `*.cram` in the folder;
3. `<id>.bam`, or the only `*.bam`.

The run stops if the folder doesn't exist, has no CRAM or BAM, or has more than one candidate. In that case, give the file in the `cram` or `bam` column.

Examples (`assets/stub/inputs/sheets/` has a test sheet for every input type):

```csv title="analysis_mastersheet.csv"
id,dragen_path
CQ-STUB-1,/path/to/batch/CQ-STUB-1/dragen
```

```csv title="fastq_mastersheet.csv"
id,read1,read2
CQ-STUB-1,/path/CQ-STUB-1_S1_L008_R1_001.fastq.gz,/path/CQ-STUB-1_S1_L008_R2_001.fastq.gz
```

```csv title="cram_mastersheet.csv"
id,cram
CQ-STUB-1,/path/CQ-STUB-1_input.cram
```

The `--cram_reference` FASTA is used to decode CRAM input.

### Patient information and sample naming

`--sample_info` points to a clinical accession log. It's off by default. The log must have the columns `Procedure`, `Accession`, `gender`, `MRN`, `Patient DOB` and `Part type`. Only rows whose `Procedure` matches `--assay_procedure_name` (a regular expression) are used; when that is unset (the default), `Procedure` must contain `--assay`.

For each sample whose `id` starts with an accession (`W<digits>-<digits>` or `<nn>WMO-<nnn>CQ<n>`, where `CQ` is `--assay_code`), the sex, MRN, DOB and specimen are filled in from the log, and the sample is **renamed** `<accession>-<mrn>-<specimen code>`. Renamed samples no longer match the wet-lab QC spreadsheet, so leave `--sample_info` off unless the spreadsheet uses the same names. Samples whose IDs are not accessions keep their IDs.

### Demultiplexing

- **Run folders.** A sample's run folder comes from its `run_directory` column; `--illumina_rundir` fills in rows that have none. Rows can name different run folders, so one batch can combine several flowcells. Every run folder is staged into the input step, and a folder that doesn't exist stops the run at startup. Run folders must have different folder names.
- **Onboard demultiplexing.** For each run folder, the pipeline first looks for its samples' FASTQs in the instrument's onboard BCLConvert output. It searches:
  - `Analysis/<n>/Data/<Sample_Project>/BCLConvert/fastq/<Sample_Project>/`, for the `Sample_Project` folder named `--assay` (plain text, ignoring case);
  - `Analysis/<n>/Data/BCLConvert/fastq/`.

  Samples are matched by their `id` in the sheet and, if given, their `lanes`. For the samples found, the FASTQs are copied into the run's work folder, so they can be staged for DRAGEN on any platform, including AWS. Rows that already have reads, a CRAM/BAM or `dragen_path` are not looked up.
- **DRAGEN BCL conversion** runs for samples not found onboard that have `flowcell`, `run_directory`, `lanes` and `index` (`Index1-Index2`), when `--run_demux true`.
  - Options: `--bcl_first_tile` (false), `--demux_umis` (true), `--demux_adapter_trim` (true).
  - If such samples need demultiplexing and `--run_demux` is false, the run stops and lists them. It also stops for samples that weren't found onboard and have no `lanes`/`index` to demultiplex with.
- A row with only one of `lanes`/`index` is ignored, with a warning.
- Both kinds of FASTQs are saved to `<demux_outdir>/<batch_name>/<batch_name>_<flowcell>/`. Nothing is written under `--demux_outdir` unless FASTQs were collected or demultiplexed. DRAGEN demultiplexing reports are also copied to `<OUTDIR>/dragen_demux_reports_<flowcell>`.

MGI XLSX samplesheets (`Content_Desc`, `Lane`, `Flowcell ID`, `Index`, `Exceptions`) are converted to CSV and their columns renamed automatically.

**Lab demux sheets.** `--input` can also be the lab's BCL Convert sheet (columns `Lanes`, `Sample ID`, `Index 1`, `Index 2`, `Sample_Project`; a trailing `*` on a header is ignored). Only rows whose `Sample_Project` is `--assay` are kept: the comparison is plain text, ignores case, and matches the whole value, so `--assay CaptureQC` doesn't select `CaptureQC_Validation`. Set `--assay` to the `Sample_Project` name the lab uses for the batch. The flowcell comes from `--illumina_rundir` or from the start of the sheet's file name.

## Wet-lab QC spreadsheet

`--qc_spreadsheet` is the wet lab's QC workbook for the batch (for example `<yyyymmdd>_QCMetrics_SOMA-Exome-cGS.xlsx`). It's separate from `--input`, and optional.

- It must have a sheet named **`QC Metrics`** with a **`SAMPLE ID`** column. It may list more samples than the batch.
- Every sample in the batch must have exactly one row, matched on its final `id`; otherwise the QC report step fails.
- The matching rows are added, with their own columns, to the `All QC` sheet of `<batch>_QC.xlsx`, and copied to the `QC Metrics - qPCR` sheet of `<batch>_Genoox.xlsx`.
- `<batch>_Genoox.xlsx` is made only when this spreadsheet is given. Its other sheets are `Single Sample Stats` (total bases, Q30 and contamination) and `Final Coverage Stats - TCP`.

Without it, the run still makes `<batch>_QC.xlsx` from the pipeline's own metrics.

## Upload to Genoox (S3)

`--aws_s3_upload` copies the batch to `<aws_s3_upload_uri>/<label>/`, where the label is `--aws_upload_label` or, by default, the batch name. The default URI is `s3://genoox-upload-wustl/gtacmgi`.

- It uploads every sample FASTQ that went into alignment (onboard, demultiplexed or given in the sheet; `Undetermined*` files are skipped) and `<batch>_Genoox.xlsx`.
- Once everything else is uploaded it writes `done.txt`, which tells Genoox the batch is complete.
- If `done.txt` already exists in the destination, the upload stops without writing anything, so a finished batch is never overwritten.
- The listing of the destination is saved as `<OUTDIR>/pipeline_info/<label>.s3_manifest.txt`.
- Credentials come from the job's environment, instance profile or the AWS config of the user running the job; none are passed by the pipeline. The `mgibio/data-transfer-aws` container (`--aws_cli_container`) runs the AWS CLI.
- Without `--qc_spreadsheet`, the pipeline warns that no Genoox workbook will be uploaded.
- The `validation`, `dhslab` and `test_inputs` profiles turn the upload off.

## Profiles

Combine a compute profile with any of the others. Profiles load in order, so later ones override earlier ones.

| Profile | Purpose |
|---|---|
| `ris2` | RIS Compute2: Slurm + Apptainer (`--slurm_partition`, `--slurm_account`, `--apptainer_cache`). |
| `ris` | RIS Compute1: LSF + Docker (`--queue`, `--user_group`, `--job_group_name`, `--host`). |
| `dragen3` … `dragen6` | Compute1 DRAGEN hosts (LSF priority `--dragen_priority`, default 100). |
| `dhslab` | Lab profiles from `conf/dhslab.config` (storage2 references, no upload): `dhslabris2`, `dhslabris2short`, `dragenaws`, `dhslabaws`. |
| `validation` | Turns off `sample_info` and the S3 upload. |
| `docker`, `singularity`, `apptainer`, `podman`, … | Generic nf-core container profiles. Each turns on only its own container engine. |
| `stub`, `test`, `test_full` | Test profiles. |
| `test_inputs` | Input-handling tests: stops after gathering samples for alignment. Run every case with `assets/stub/inputs/run_input_tests.py` (see [its README](../assets/stub/inputs/README.md)). |

## Parameters

[`nextflow_schema.json`](../nextflow_schema.json) has the full list with descriptions; `nextflow run main.nf --help` prints it. The main groups:

**Assay and inputs**
- `--input`, `--batch_name`, `--outdir`, `--qc_spreadsheet`, `--sample_info`, `--require_patient_sex` (false).
- `--run_demux` (false), `--run_alignment` (true), `--run_analysis` (true), `--realign` (false).
- `--illumina_rundir`: run folder for demultiplexing and onboard FASTQ collection, for rows with no `run_directory`.
- `--demux_outdir`: where demultiplexed FASTQs are saved.
- `--assay` (`CaptureQC`): the `Sample_Project` to process, as plain text. It selects lab demux-sheet rows and the onboard Sample_Project folder.
- `--assay_procedure_name` (unset): regular expression for the `Procedure` column of `--sample_info`.
- `--assay_code` (`CQ`): procedure code in accession ids.

**Assay reference files** (defaults in `assets/data/`):
- `--targets_bed` (`SOMA.targets.bed.gz`): capture targets for DRAGEN and coverage;
- `--haplotect_file` (`SOMA.haplotect.bed`).

The run stops at the start if `--targets_bed` is unset, or if `--run_alignment` is on and `--refdir` is unset.

**DRAGEN**
- References: `--refdir`, `--adapter_fasta`, `--cram_reference`, `--fasta`, `--intermediate_dir`, `--local_dragen_container`, `--local_dragen_path`.
- UMI: `--dragen_enable_umi_solid` (true), `--dragen_enable_umi_liquid` (false), `--dragen_umi_readfamily_size` (1). With UMIs on, DRAGEN does not mark duplicates.
- SV, CNV, MSI, TMB, mutational signatures and virus detection are off (`--dragen_enable_sv`, `--dragen_enable_cnv`, `--dragen_run_*`).

**QC**
- `--coverage_qc_levels` (`100,500,1000,1500`), `--coverage_per_transcript` (false), `--haplotect_mle_minsites` (10).
- The metrics in `<batch>_QC.xlsx`, in column order, and their thresholds are in `assets/data/assay_qc_parameters.config`. A threshold is `null` (report only), `[min]` or `[min, max]`.

**Upload**
- `--aws_s3_upload` (false), `--aws_s3_upload_uri`, `--aws_upload_label`, `--aws_cli_container`.

**Compute**
- `--slurm_partition` (`condo-dspencer`), `--slurm_account`, `--apptainer_cache`;
- `--queue`, `--user_group`, `--job_group_name` (`/cle/nf/captureqc`), `--host`, `--dragen_priority`.

## Releases

Releases are made with the **Make tagged release** GitHub workflow (`.github/workflows/make_tagged_release.yml`), run by hand from the Actions tab with a branch and a tag name. For tag `<tag>` it:

1. Reads the `cle-mopath-nflib` commit pinned by the branch, and the container images named in that commit's `conf/mopath.config`.
2. Checks that none of the tags below exist yet. If any does, it stops before creating anything.
3. Tags that nflib commit `captureqc-<tag>` in `cle-mopath-nflib`.
4. Tags each image `captureqc-<tag>` (for example `docker-mopathtools:captureqc-<tag>`). The existing image is retagged, not rebuilt, so a later rebuild under a date tag doesn't change the release.
5. Writes `conf/mopath_release.config`, setting `mopath_tools_container` and `mopath_vep_container` to the `captureqc-<tag>` images and `manifest.version` to `<tag>`.
6. Removes `assets/stub`, commits, tags `<tag>` and creates a GitHub release. The release notes start with the nflib tag and commit and each image's tag and digest.

On branches `conf/mopath_release.config` contains comments only; don't edit it by hand. It's included last in `nextflow.config`, so in a release it overrides `mopath.config`. Parameters given on the command line still take precedence.

**One-time setup**

1. **Create the token** that lets the workflow tag `cle-mopath-nflib`: a fine-grained personal access token with resource owner `dhslab`, access to `cle-mopath-nflib` only, and **Contents: Read and write**. The token made for `cle-chromoseq` or `cle-gatewayseq` works here too, if it hasn't expired. See cle-chromoseq's `docs/usage.md` for the step-by-step.
2. **Save it as a secret** in `cle-captureqc`: repository **Settings** → **Secrets and variables** → **Actions** → **New repository secret**, name `NFLIB_RELEASE_TOKEN`. Or:
   ```bash
   gh secret set NFLIB_RELEASE_TOKEN --repo dhslab/cle-captureqc
   ```
3. **Let the workflow tag the images.** For each of `docker-mopathtools` and `docker-vep113`: open the package → **Package settings** → **Manage Actions access** → **Add repository** → `cle-captureqc`, role **Write**.

**Making a release**

1. On GitHub, open `cle-captureqc` → **Actions** → **Make tagged release** → **Run workflow**.
2. **Use workflow from:** the branch to release, normally `dev`. Don't pick a branch with an older copy of the workflow (such as `main`, until `dev` is merged into it): that copy doesn't tag nflib or the images.
3. **Tag name:** a name not used before.
4. Click **Run workflow** and open the run to follow its steps.

The release commit exists only under the tag; the branch isn't changed. If the run fails after the nflib or image tags were created, delete those `captureqc-<tag>` tags before running again with the same tag name. To run a release: `nextflow run dhslab/cle-captureqc -r <tag> ...`.

## Nextflow tips

- **Params file.** Put parameters in YAML/JSON and pass `-params-file params.yaml`. Don't set parameters with `-c`. Use `-c` only for resources, executors and module `ext.args`.
- **`-resume`** reuses cached tasks whose inputs haven't changed. `nextflow log` lists earlier run names.
- **Run in the background** with `-bg`, `screen`/`tmux`, or as a cluster job that submits the other jobs.
- **JVM memory.** Set `NXF_OPTS='-Xms1g -Xmx4g'` to cap the Nextflow head job's memory.
- **Resources.** Defaults are in `conf/base.config`; DRAGEN resources are in the `dragen*`/`dhslab` profiles. Override them with a `-c` config `process { withName: ... }` block.
