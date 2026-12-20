/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    IMPORT MODULES / SUBWORKFLOWS / FUNCTIONS
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/
include { RUN_DIRECTORIES                  } from '../cle-mopath-nflib/subworkflows/run_directories'
include { PREPARE_INPUT                    } from '../cle-mopath-nflib/modules/prepare_input'
include { PUBLISH_DEMUX_PATH               } from '../cle-mopath-nflib/modules/publish_demux_path'
include { DEMULTIPLEX                      } from '../cle-mopath-nflib/subworkflows/demultiplex'
include { GATHER_ALIGNMENT_SAMPLES         } from '../cle-mopath-nflib/subworkflows/gather_alignment_samples'
include { DRAGEN_ALIGNMENT_MULTI as DRAGEN_ALIGNMENT } from '../cle-mopath-nflib/modules/dragen_alignment_multi'
include { COVERAGE_ANALYSIS                } from '../cle-mopath-nflib/modules/coverage_analysis'
include { ESTIMATE_HAPLOTECT_CONTAMINATION } from '../cle-mopath-nflib/modules/estimate_haplotect_contamination'
include { COLLECT_QC_METRICS               } from '../cle-mopath-nflib/modules/collect_qc_metrics'
include { reportParametersJson             } from '../cle-mopath-nflib/functions/pipeline_params'
include { CREATE_QC_REPORT                 } from '../modules/local/create_qc_report'
include { AWS_S3_UPLOAD                    } from '../modules/local/aws_s3_upload'
include { paramsSummaryMap                 } from 'plugin/nf-schema'
include { paramsSummaryMultiqc             } from '../subworkflows/nf-core/utils_nfcore_pipeline'
include { softwareVersionsToYAML           } from '../subworkflows/nf-core/utils_nfcore_pipeline'
include { methodsDescriptionText           } from '../subworkflows/local/utils_nfcore_cle-captureqc_pipeline'
include { MULTIQC                          } from '../modules/nf-core/multiqc/main'

// Parse CSV files from PREPARE_INPUT for each sample into 'meta'
def generateMetaFromCsv(csv_file) {
    def lines = csv_file.text.readLines()
    def headers = lines[0].split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)*.replaceAll(/^"|"$/, '')

    return lines.drop(1).collect { line ->
        def fields = line.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)*.replaceAll(/^"|"$/, '')
        [headers, fields].transpose().collectEntries { k, v -> v ? [(k): v] : [:] }
    }.findAll { row -> row }
}

// --realign: add the CRAM (or, failing that, BAM) found in a sample's dragen_path,
// which GATHER_ALIGNMENT_SAMPLES passes straight to DRAGEN for realignment.
// Prefers <id>.cram / <id>.bam, else the only *.cram / *.bam in the folder.
def addDragenAlignmentFile(meta) {
    if (!meta.dragen_path || meta.cram || meta.bam) {
        return meta
    }
    def dragen_dir = file(meta.dragen_path)
    if (!dragen_dir.isDirectory()) {
        error("--realign: dragen_path for sample '${meta.id}' is not a directory: ${meta.dragen_path}")
    }
    def found = ['cram', 'bam'].findResult { ext ->
        def named = file("${dragen_dir}/${meta.id}.${ext}")
        if (named.exists()) {
            return [ ext, named ]
        }
        def matches = files("${dragen_dir}/*.${ext}")
        if (matches.size() > 1) {
            error("--realign: more than one .${ext} file in dragen_path for sample '${meta.id}' (${matches*.name.join(', ')}); give the file in the cram or bam column instead")
        }
        return matches ? [ ext, matches[0] ] : null
    }
    if (!found) {
        error("--realign: no .cram or .bam file found in dragen_path for sample '${meta.id}': ${meta.dragen_path}")
    }
    log.info("--realign: sample '${meta.id}' will be realigned from ${found[1]}")
    return meta + [ (found[0]): found[1].toString() ]
}

/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    RUN MAIN WORKFLOW
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/

workflow CAPTUREQC {

    take:
    ch_input_samplesheet // channel: [ path(file) ]

    main:

    /*
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    Channels for input parameters
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    */

    def batch_name = params.batch_name ?: new java.util.Date().format('yyyyMMdd') + '_CaptureQC'

    if (params.aws_s3_upload && !params.aws_s3_upload_uri) {
        error("params.aws_s3_upload is set but params.aws_s3_upload_uri is not.")
    }

    // Without these, DRAGEN and the QC steps would be skipped without an error
    if (!params.targets_bed) {
        error("No targets BED file given: set --targets_bed")
    }
    if (params.run_alignment && !params.refdir) {
        error("No DRAGEN reference directory given: set --refdir, or turn off --run_alignment")
    }

    // Illumina run directories: run_directory values in the sheet plus params.illumina_rundir
    RUN_DIRECTORIES (
        ch_input_samplesheet
    )

    // Sample information
    def ch_sample_information = params.sample_info
        ? channel.fromPath(params.sample_info, checkIfExists: true).collect()
        : []

    // DRAGEN reference directory
    def ch_dragen_reference_dir = params.refdir
        ? channel.fromPath(params.refdir, type: 'dir', checkIfExists: true).collect()
        : channel.empty()

    // Reference for CRAM decoding (input CRAMs to realign)
    def ch_cram_reference = params.cram_reference
        ? channel.fromPath(params.cram_reference, checkIfExists: true).collect()
        : []

    // FastA reference (coverage and haplotect)
    def ch_fasta_reference = params.fasta
        ? channel.fromPath("${params.fasta}*", checkIfExists: true).collect()
        : channel.empty()

    // DRAGEN intermediate directory
    def ch_dragen_intermediate_dir = [ [], [] ]
    if (params.intermediate_dir?.toString()?.startsWith('/staging')) {
        ch_dragen_intermediate_dir = channel.of(params.intermediate_dir).map { dir -> [ dir, [] ] }.collect()
    } else if (params.intermediate_dir) {
        ch_dragen_intermediate_dir = channel.fromPath(params.intermediate_dir, type: 'dir', checkIfExists: true).map { dir -> [ [], dir ] }.collect()
    }

    // Assay targets BED file (*.targets.bed.gz: DRAGEN variant calling, UMI and coverage metrics, coverage report)
    def ch_targets_bed = params.targets_bed
        ? channel.fromPath(params.targets_bed, checkIfExists: true).collect()
        : channel.empty()

    // DRAGEN alignment inputs
    def dragen_input_files = [
        params.adapter_fasta  ? "${params.adapter_fasta}"   : null,
        params.cram_reference ? "${params.cram_reference}*" : null
    ].findAll { f -> f }

    def ch_dragen_alignment_inputs = (dragen_input_files
            ? channel.fromPath(dragen_input_files, checkIfExists: true)
            : channel.empty())
        .mix(ch_targets_bed)
        .collect()

    // Haplotect BED file
    def ch_haplotect_file = params.haplotect_file
        ? channel.fromPath(params.haplotect_file, checkIfExists: true).collect()
        : channel.empty()

    // Wet lab QC spreadsheet ('QC Metrics' sheet); rows matching the samplesheet ids go to the
    // 'QC Metrics - qPCR' sheet of the Genoox workbook, which is only made when this is given
    def ch_qc_spreadsheet = params.qc_spreadsheet
        ? channel.fromPath(params.qc_spreadsheet, checkIfExists: true).collect()
        : []
    if (params.aws_s3_upload && !params.qc_spreadsheet) {
        log.warn("params.aws_s3_upload is set but params.qc_spreadsheet is not: no Genoox QC workbook will be made or uploaded.")
    }

    // Assay QC metrics and thresholds as JSON
    def ch_assay_qc_parameters_json = channel
        .of(groovy.json.JsonOutput.toJson(params.assay_qc_parameters))
        .collectFile(name: 'assay_qc_parameters.json').collect()

    // Reported pipeline parameters, saved with the run information
    channel
        .of(reportParametersJson(params, file("${projectDir}/nextflow_schema.json")))
        .collectFile(name: 'pipeline_params.json', storeDir: "${params.outdir}/pipeline_info")

    ch_versions          = channel.empty()
    ch_dragen_usage      = channel.empty()
    ch_dragen_output     = channel.empty()

    //
    // MODULE: Parse the input sheet into sample metadata and the samples for each entry point
    //         (DRAGEN demux, alignment, QC only), and collect onboard-demultiplexed FASTQs
    //         found in the run directories (demux_path)
    //
    PREPARE_INPUT (
        ch_input_samplesheet,
        ch_sample_information,
        RUN_DIRECTORIES.out.run_directories
    )
    ch_versions = ch_versions.mix(PREPARE_INPUT.out.versions)

    //
    // MODULE: Publish onboard-demultiplexed FASTQs (one task per flowcell; none if none were found)
    //
    PUBLISH_DEMUX_PATH (
        PREPARE_INPUT.out.demux_path.flatten()
    )

    //
    // SUBWORKFLOW: Demultiplex samples
    //
    DEMULTIPLEX (
        PREPARE_INPUT.out.samples_to_demux
    )
    ch_versions = ch_versions.mix(DEMULTIPLEX.out.versions)

    //
    // SUBWORKFLOW: Gather alignment samples (BAM/CRAM realignment, sheet reads/fastq_list/demux_path,
    //              plus demultiplexed samples from DEMULTIPLEX above)
    //
    GATHER_ALIGNMENT_SAMPLES (
        PREPARE_INPUT.out.samples_to_align
            .map { csv -> generateMetaFromCsv(csv) }
            .flatten()
            .map { meta -> params.realign ? addDragenAlignmentFile(meta) : meta },
        DEMULTIPLEX.out.demux_output.ifEmpty([]),
        ch_cram_reference
    )
    ch_versions = ch_versions.mix(GATHER_ALIGNMENT_SAMPLES.out.versions)

    ch_alignment_samples = PREPARE_INPUT.out.sample_metadata
        .map { csv -> generateMetaFromCsv(csv) }
        .flatten()
        .map { meta -> [ meta.id, meta ] }
        .join(GATHER_ALIGNMENT_SAMPLES.out.samples)
        .map { _id, meta, reads, fastq_list, alignment_file -> [ meta, reads, fastq_list, alignment_file ] }

    ch_alignment_samples.dump(tag: 'gather_alignment_samples:ch_alignment_samples', pretty: true)

    //
    // MODULE: Perform sample alignment
    //
    if (params.run_alignment) {
        DRAGEN_ALIGNMENT (
            ch_alignment_samples,
            ch_dragen_intermediate_dir,
            ch_dragen_reference_dir,
            ch_dragen_alignment_inputs,
            []
        )
        ch_dragen_output = ch_dragen_output.mix(DRAGEN_ALIGNMENT.out.dragen_output)
        ch_versions      = ch_versions.mix(DRAGEN_ALIGNMENT.out.versions)
        ch_dragen_usage  = ch_dragen_usage.mix(DRAGEN_ALIGNMENT.out.usage)

        // Output DRAGEN usage information
        ch_dragen_usage
            .map { usage_file ->
                def accession = usage_file.getSimpleName().split("_usage")[0]
                def data = usage_file.text.split("\\: ").join('\t')
                return "Accession\tLicense Type\tUsage\n${accession}\t${data}"
            }
            .collectFile(
                name      : "DRAGEN_usage.tsv",
                keepHeader: true,
                storeDir  : "${params.outdir}/pipeline_info"
            )
    }

    //
    // Samples with an existing DRAGEN output directory (sheet dragen_path) are only re-analyzed
    //
    ch_dragen_output = ch_dragen_output.mix(
        PREPARE_INPUT.out.samples_to_summarize
            .map { csv -> generateMetaFromCsv(csv) }
            .flatten()
            .filter { meta -> meta.dragen_path }
            .map { meta -> [ meta, file("${meta.dragen_path}/*", checkIfExists: true) ] }
    )

    ch_qc_report     = channel.empty()
    ch_genoox_report = channel.empty()

    if (params.run_analysis) {
        ch_dragen_crams = ch_dragen_output
            .map { meta, files -> [ meta, files.findAll { f -> f.name.endsWith('.cram') || f.name.endsWith('.crai') } ] }

        //
        // MODULE: Coverage over the assay targets
        //
        COVERAGE_ANALYSIS (
            ch_dragen_crams,
            ch_targets_bed,
            ch_fasta_reference
        )
        ch_versions = ch_versions.mix(COVERAGE_ANALYSIS.out.versions)

        //
        // MODULE: Estimate haplotect contamination
        //
        ESTIMATE_HAPLOTECT_CONTAMINATION (
            ch_dragen_crams,
            ch_fasta_reference,
            ch_haplotect_file
        )
        ch_versions = ch_versions.mix(ESTIMATE_HAPLOTECT_CONTAMINATION.out.versions)

        //
        // MODULE: Collect DRAGEN, coverage and haplotect QC metrics for each sample
        //
        COLLECT_QC_METRICS (
            ch_dragen_output
                .map { meta, files -> [ meta, files.findAll { f -> f.name.endsWith('.csv') } ] }
                .join(COVERAGE_ANALYSIS.out.report, failOnMismatch: true, failOnDuplicate: true)
                .join(ESTIMATE_HAPLOTECT_CONTAMINATION.out.out_file, failOnMismatch: true, failOnDuplicate: true)
                .map { meta, csvs, coverage, haplotect -> [ meta, [ csvs, coverage, haplotect ].flatten() ] }
        )
        ch_versions = ch_versions.mix(COLLECT_QC_METRICS.out.versions)

        //
        // MODULE: Batch QC spreadsheet and Genoox workbook
        //
        CREATE_QC_REPORT (
            COLLECT_QC_METRICS.out.qc_report.map { _meta, json -> json }.collect(),
            PREPARE_INPUT.out.sample_metadata,
            ch_assay_qc_parameters_json,
            ch_qc_spreadsheet,
            batch_name
        )
        ch_versions = ch_versions.mix(CREATE_QC_REPORT.out.versions)
        ch_qc_report     = CREATE_QC_REPORT.out.qc_report
        ch_genoox_report = CREATE_QC_REPORT.out.genoox_report
    }

    //
    // MODULE: Upload sample FASTQs and the Genoox workbook to S3
    //
    if (params.aws_s3_upload) {
        AWS_S3_UPLOAD (
            ch_alignment_samples
                .map { _meta, reads, _fastq_list, _alignment_file -> reads }
                .flatten()
                .filter { f -> f.name ==~ /.*\.f(ast)?q\.gz$/ }
                .collect()
                .ifEmpty([]),
            ch_genoox_report.ifEmpty([]),
            params.aws_upload_label ?: batch_name
        )
        ch_versions = ch_versions.mix(AWS_S3_UPLOAD.out.versions)
    }

    //
    // Collate and save software versions
    //
    ch_collated_versions = softwareVersionsToYAML(ch_versions)
        .collectFile(
            storeDir: "${params.outdir}/pipeline_info",
            name    : 'cle-captureqc_software_mqc_versions.yml',
            sort    : true,
            newLine : true
        )

    //
    // MODULE: MultiQC
    //
    def ch_multiqc_config = channel.fromPath("${projectDir}/assets/multiqc_config.yml", checkIfExists: true)

    def ch_multiqc_custom_config = params.multiqc_config
        ? channel.fromPath(params.multiqc_config, checkIfExists: true)
        : channel.empty()

    def ch_multiqc_logo = params.multiqc_logo
        ? channel.fromPath(params.multiqc_logo, checkIfExists: true)
        : channel.empty()

    def ch_multiqc_custom_methods_description = params.multiqc_methods_description
        ? file(params.multiqc_methods_description, checkIfExists: true)
        : file("${projectDir}/assets/methods_description_template.yml", checkIfExists: true)

    def summary_params         = paramsSummaryMap(workflow, parameters_schema: "nextflow_schema.json")
    def ch_workflow_summary    = channel.value(paramsSummaryMultiqc(summary_params))
    def ch_methods_description = channel.value(methodsDescriptionText(ch_multiqc_custom_methods_description))

    ch_multiqc_files = ch_collated_versions
        .mix(
            ch_workflow_summary.collectFile(name: 'workflow_summary_mqc.yaml'),
            ch_methods_description.collectFile(name: 'methods_description_mqc.yaml', sort: true)
        )

    MULTIQC (
        ch_multiqc_files.collect(),
        ch_multiqc_config.toList(),
        ch_multiqc_custom_config.toList(),
        ch_multiqc_logo.toList(),
        [],
        []
    )

    emit:
    qc_report      = ch_qc_report                   // channel: [ path(file) ]
    multiqc_report = MULTIQC.out.report.toList()    // channel: [ path(file) ]
    versions       = ch_versions                    // channel: [ path(file) ]
}

/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    THE END
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/
