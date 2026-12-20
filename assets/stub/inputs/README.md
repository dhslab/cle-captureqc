# Input tests

Stub-mode tests for every kind of sample input the pipeline accepts. Each test runs the
pipeline with `-profile test_inputs`, which stops after `GATHER_ALIGNMENT_SAMPLES`, so it
checks input handling only: routing in `PREPARE_INPUT`, onboard FASTQ collection and
publishing, DRAGEN demux, and gathering samples for alignment. Alignment and analysis
are not run.

## Running

```bash
# every case
python3 assets/stub/inputs/run_input_tests.py --profile <docker|singularity|apptainer>

# some cases (name contains a word), or list them
python3 assets/stub/inputs/run_input_tests.py --profile docker onboard demux
python3 assets/stub/inputs/run_input_tests.py --list
```

The runner always launches the pipeline from the repository root, because the sheets use
paths relative to it. Each case takes about 20–30 s. Output goes to a new temporary folder
(or `--base <folder>`); each case's full Nextflow output is in `<base>/<case>/output.txt`.
The script exits non-zero if any case fails.

Without containers, pass a config with `-c` that puts the pipeline's scripts on the `PATH`:

```groovy
process.beforeScript = "export PATH=<repo>/cle-mopath-nflib/bin:<repo>/bin:\$PATH PYTHONPATH=<repo>/cle-mopath-nflib/bin"
```

`conf/test_inputs.config` limits each task to 2 CPUs and 6 GB.

## What each case checks

For each case the runner checks which samples `PREPARE_INPUT` sends to analysis only
(`summary_analysis_samples.csv`), alignment (`alignment_samples.csv`) and DRAGEN demux
(`demux_samples.csv`); which samples `GATHER_ALIGNMENT_SAMPLES` emits; and what is published
under `<outdir>/demux_fastq/STUB/`. When nothing should be published, it checks that the
`demux_fastq` folder is not created. Samples waiting for demux are listed in both
`alignment_samples.csv` and `demux_samples.csv`.

Repeated ids are allowed when the rows add input for one sample (reads, `fastq_list`,
`demux_path`, CRAM/BAM or demultiplexing rows); they are aligned together. `prepare_input.py`
stops the run when an id with a `dragen_path` has any other row, when rows for one id disagree
on sex, MRN, accession, DOB, specimen or exception, when different sheet ids become the same
sample name, or when demultiplexing rows give one sample two indexes in a lane or two samples
the same index in a lane.

| Case | Sheet (`sheets/`) | Extra options | Expected |
|---|---|---|---|
| `dragen_path` | `dragen_path.csv` | | Analysis only; nothing aligned |
| `dragen_path_realign` | `dragen_path.csv` | `--realign` | Realigned from the CRAM in `dragen_path` |
| `cram` | `cram.csv` | | Aligned from CRAM |
| `bam` | `bam.csv` | | Aligned from BAM |
| `reads` | `reads.csv` | | Aligned from `read1`/`read2` |
| `reads_xlsx` | `reads.xlsx` | | Same, from an Excel sheet |
| `fastq_list` | `fastq_list.csv` | | Aligned from a DRAGEN `fastq_list.csv` (relative paths) |
| `multi_fastq_list` | `multi_fastq_list.csv` | | Two `fastq_list.csv` files per sample |
| `demux_path` | `demux_path.csv` | | Aligned from a folder of demultiplexed FASTQs |
| `dragen_demux` | `dragen_demux.csv` | `--run_demux` | DRAGEN demux; published to `STUB_22GLYYLT3/` and `STUB.fastq_list.csv` |
| `lab_demux_sheet` | `22GLYYLT3_20240119_lab_demux_sheet.csv` | `--illumina_rundir assets/stub/demux_fastq --run_demux --require_patient_sex false` | Lab demux-sheet format; the MyeloSeq row is dropped |
| `lab_demux_sheet_project` | `22GLYYLT3_20240119_lab_demux_sheet_project.csv` | as `lab_demux_sheet`, plus `--assay CaptureQC_Validation` | Only the `CaptureQC_Validation` row is kept; the `CaptureQC` and `MyeloSeq_Validation` rows are dropped |
| `dragen_demux_lane_groups` | `dragen_demux_lane_groups.csv` | `--run_demux` | One sample on two rows of a flowcell (lane 3 and lane 4, different indexes); both rows kept |
| `onboard` | `onboard.csv` | `--illumina_rundir onboard_runs/…B22ONBRD02` | Onboard FASTQs from two run folders, one from the sheet and one from `--illumina_rundir`; each published with `Reports/RunParameters.xml` |
| `onboard_and_dragen_demux` | `onboard_and_dragen_demux.csv` | `--run_demux` | One sample found onboard, the other DRAGEN-demuxed from a second flowcell |
| `error_read1_only` | `error_read1_only.csv` | | Fails: only read1 given |
| `error_missing_cram` | `error_missing_cram.csv` | | Fails: CRAM not found |
| `error_missing_run_directory` | `error_missing_run_directory.csv` | | Fails at startup: run folder not found |
| `error_demux_not_allowed` | `dragen_demux.csv` | | Fails: samples need demux but `--run_demux` is off |
| `error_duplicate_dragen_path` | `error_duplicate_dragen_path.csv` | | Fails: an id with a `dragen_path` is listed twice |
| `error_dragen_path_and_reads` | `error_dragen_path_and_reads.csv` | | Fails: an id has a `dragen_path` and a row of reads |
| `error_conflicting_sex` | `error_conflicting_sex.csv` | | Fails: rows for one id disagree on `sex` |
| `error_demux_lane_index_conflict` | `error_demux_lane_index_conflict.csv` | `--run_demux` | Fails: one sample has two indexes in the same lane |
| `error_demux_index_clash` | `error_demux_index_clash.csv` | `--run_demux` | Fails: two samples share an index in the same lane |
| `error_fastq_list_no_match` | `error_fastq_list_no_match.csv` | | Fails: no `RGSM` row for the sample |

## Files

- `sheets/`: one input sheet per case. Paths are relative to the repository root.
- `onboard_runs/`: two fake Illumina run folders with onboard (BCLConvert) FASTQs.
  - `20260101_LH00000_0001_A22ONBRD01`: Sample_Project layout
    (`Analysis/1/Data/CaptureQC/BCLConvert/fastq/CaptureQC/`), two lanes, a
    `Reports/fastq_list.csv`, and `RunParameters.xml` at the run root.
  - `20260102_LH00000_0002_B22ONBRD02`: top-level layout
    (`Analysis/1/Data/BCLConvert/fastq/`), no `fastq_list.csv`, and `RunParameters.xml`
    only under `Analysis/1/`.
- `references/`: empty or tiny placeholders for the reference parameters checked at startup.

The tests also use the shared stub data in `assets/stub/demux_fastq/`,
`assets/stub/alignment_files/` and `assets/stub/dragen_path/`, which the module `stub:`
blocks copy from. All of it is synthetic: the FASTQs hold a few random reads each, and the
CRAM, BAM and index files are text placeholders, which is enough because stub mode only
copies them. The samples are `CQ-STUB-1` and `CQ-STUB-2`. The layout and cases follow
cle-chromoseq's input tests.

## Adding a case

Add a sheet to `sheets/` and an entry to `CASES` in `run_input_tests.py` with the ids you
expect in each routing file, the ids gathered, and the published paths (or `None` when
nothing should be published). For an error case, give the text the run should fail with.
