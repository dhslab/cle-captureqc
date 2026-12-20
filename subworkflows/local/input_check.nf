/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    IMPORT MODULES / SUBWORKFLOWS / FUNCTIONS
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/

include { CONVERT_XLSX_TO_CSV } from '../../cle-mopath-nflib/modules/convert_xlsx_to_csv'

/*
========================================================================================
    SUBWORKFLOW TO CHECK INPUTS
========================================================================================
*/

workflow INPUT_CHECK {

    take:
    input          //  string: Path to input samplesheet

    main:
    ch_input    = channel.empty()
    ch_versions = channel.empty()

    /*
    ================================================================================
                        Process input MGI samplesheet
    ================================================================================
    */

    if (input) {
        // Verify input samplesheet has a file extension in [xlsx,csv,tsv]
        if (hasExtension(input, 'xlsx')) {
            CONVERT_XLSX_TO_CSV (
                channel.fromPath(input, checkIfExists: true)
            )
            ch_versions = ch_versions.mix(CONVERT_XLSX_TO_CSV.out.versions)

            ch_input = CONVERT_XLSX_TO_CSV.out.csv

        } else if (hasExtension(input, 'csv') || hasExtension(input, 'tsv')) {
            ch_input = channel.fromPath(input, checkIfExists: true)
        } else {
            error("Input samplesheet input does not end in `.{xlsx,csv,tsv}`!")
        }
    }

    emit:
    input    = ch_input     // channel: [ path(file) ]
    versions = ch_versions  // channel: [ path(file) ]

}

/*
========================================================================================
    FUNCTIONS
========================================================================================
*/

// Get file extension
def hasExtension(file_path, extension) {
    file_path.toString().toLowerCase().endsWith(extension.toLowerCase())
}
