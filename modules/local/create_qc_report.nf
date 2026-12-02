process CREATE_QC_REPORT {
    tag "${batch_name}"
    label "process_low"

    container "${params.mopath_tools_container}"

    input:
    path(qc_jsons, stageAs: "qc_metrics/*")
    path(sample_metadata)
    path(assay_qc_parameters)
    path(qc_spreadsheet)
    val(batch_name)

    output:
    path("${batch_name}_QC.xlsx")                     , emit: qc_report
    path("${batch_name}_Genoox.xlsx"), optional: true , emit: genoox_report
    path("versions.yml")                              , emit: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def args = [
        sample_metadata  ? "--metadata ${sample_metadata}"      : "",
        qc_spreadsheet   ? "--qc-spreadsheet ${qc_spreadsheet}" : "",
        task.ext.args    ?: ""
    ].findAll().join(' ').trim()
    """
    create_qc_report.py \\
        ${args} \\
        --qc-parameters ${assay_qc_parameters} \\
        --batch "${batch_name}" \\
        --qc-json qc_metrics/*.qc_metrics.json

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        create_qc_report: \$(create_qc_report.py --version | cut -d ' ' -f2)
    END_VERSIONS
    """

    stub:
    def genoox = qc_spreadsheet ? "\"${batch_name}_Genoox.xlsx\"" : ""
    """
    touch "${batch_name}_QC.xlsx" ${genoox}

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        create_qc_report: \$(create_qc_report.py --version | cut -d ' ' -f2)
    END_VERSIONS
    """
}
