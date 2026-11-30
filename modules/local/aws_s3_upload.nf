// Upload the sample FASTQs and the Genoox QC workbook to S3, then write a
// done.txt marker once everything else is uploaded (the receiver starts on
// the marker). Credentials come from the environment/instance profile or the
// AWS config of the user running the job; none are passed in here.
process AWS_S3_UPLOAD {
    tag "${upload_label}"
    label "process_low"

    container "${params.aws_cli_container}"

    input:
    path(fastqs, stageAs: "xfer_staging/*")
    path(qc_files, stageAs: "xfer_staging/*")
    val(upload_label)

    output:
    path("${upload_label}.s3_manifest.txt"), emit: manifest
    path("versions.yml")                   , emit: versions

    when:
    task.ext.when == null || task.ext.when

    script:
    def destination = "${params.aws_s3_upload_uri.replaceAll('/+$', '')}/${upload_label}"
    def args        = task.ext.args ?: ""
    """
    # Refuse to overwrite a batch that is already complete
    if aws s3 ls "${destination}/done.txt" > /dev/null 2>&1; then
        echo "ERROR: ${destination}/done.txt already exists; not uploading again" >&2
        exit 1
    fi

    aws s3 cp xfer_staging "${destination}/" \\
        --recursive \\
        --follow-symlinks \\
        --only-show-errors \\
        --exclude "Undetermined*" \\
        ${args}

    touch done.txt
    aws s3 cp done.txt "${destination}/done.txt" --only-show-errors

    aws s3 ls "${destination}/" > "${upload_label}.s3_manifest.txt"

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        awscli: \$(aws --version 2>&1 | cut -d ' ' -f1 | cut -d '/' -f2)
    END_VERSIONS
    """

    stub:
    def destination = "${params.aws_s3_upload_uri.replaceAll('/+$', '')}/${upload_label}"
    """
    ls -L xfer_staging | sed 's|^|${destination}/|' > "${upload_label}.s3_manifest.txt"
    echo "${destination}/done.txt" >> "${upload_label}.s3_manifest.txt"

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        awscli: stub
    END_VERSIONS
    """
}
