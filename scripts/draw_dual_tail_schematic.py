"""Redraw the approved schematic from cached results; never simulate or measure."""
import argparse
import hashlib
import json
from pathlib import Path

from amplitude_validation import load_saved_record
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.eye_opening_overlay import (
    export_drawings, overlay_geometry, SCHEMATIC_ANNOTATIONS, SCHEMATIC_SIZE_INCHES,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=Path('drawings/dual_tail_overlay'))
    parser.add_argument('--output-dir', type=Path,
                        default=Path('drawings/dual_tail_overlay/approved_label_revision'))
    args = parser.parse_args()
    source, output = args.source_dir.resolve(), args.output_dir.resolve()
    if source == output or not source.is_dir():
        parser.error('Use an existing saved source and a separate output directory.')
    # Protect saved measurements and every existing grayscale export in the source.
    protected = [p for p in source.rglob('*') if p.is_file()
                 and output not in p.parents]
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    saved = json.loads((source/'dual_tail_drawing_settings.json').read_text())
    record = load_saved_record(source, source)
    before = overlay_geometry(record)
    geometry = export_drawings(record, output, PlotSettings(**saved['plot_settings']),
                               figure_number=saved['figure_number'], schematic_only=True)
    assert geometry == before
    assert geometry == json.loads((source/'dual_tail_vertices.json').read_text())
    assert json.loads((output/'dual_tail_display_projection.json').read_text()) == json.loads(
        (source/'dual_tail_display_projection.json').read_text())
    for path, digest in hashes.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, path
    verification = dict(
        source_files_unchanged=len(hashes), numerical_results_unchanged=True,
        vertex_coordinates_unchanged=True, display_projection_unchanged=True,
        grayscale_exports_untouched=True, simulation_performed=False,
        schematic_size_inches=SCHEMATIC_SIZE_INCHES,
        annotation_settings=SCHEMATIC_ANNOTATIONS,
    )
    (output/'verification.json').write_text(json.dumps(verification, indent=2))
    print(f'Schematic exported to {output}; {len(hashes)} source files unchanged.')


if __name__ == '__main__':
    main()
