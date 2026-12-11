"""Compare native saved polylines, exact Smooth Eye 2x/4x and raw bins.

All products are drawn from one persisted waveform.npz; no generation or fitting.
"""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import time
from types import MappingProxyType
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LogNorm
from dual_tail_characterization.config import Config
from dual_tail_characterization.waveform import Waveform
from dual_tail_characterization.experiment_config import ExperimentConfig
from dual_tail_characterization.experiment_backend import RunData
from dual_tail_characterization.run_controller import RunRecord,now
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run,eye_data,_selection
from dual_tail_characterization.eyes import extract_eye
from dual_tail_characterization.smooth_eye import accumulate_coverage,sample_window


def load_saved(directory):
    snapshot=ExperimentConfig.parse(json.loads((directory/'gui_config.json').read_text(encoding='utf-8')))
    with np.load(directory/'waveform.npz',allow_pickle=False) as saved:
        def arr(key):return saved[key].copy()
        c=Config(**json.loads(str(saved['config_json'])))
        w=Waveform(c,*(arr(k) for k in ('time','ideal','noiseless','final','symbol_indices','symbol_amplitudes','symbol_boundaries')),
            tuple(map(float,saved['valid_interval'])),json.loads(str(saved['metadata_json'])),arr('guard_symbol_indices'),
            *(arr(k) if k in saved else None for k in ('symbol_centers','symbol_endpoint_values','endpoint_standard_normals')))
        arrays={key[len('experiment_'):]:arr(key) for key in saved.files if key.startswith('experiment_') and saved[key].ndim>0}
    for value in vars(w).values():
        if isinstance(value,np.ndarray):value.flags.writeable=False
    for value in arrays.values():value.flags.writeable=False
    return snapshot,RunData(snapshot.mode,w,MappingProxyType(arrays),(),'Loaded persisted samples; no generation or measurements')


def hashes(directory):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir() if p.suffix in ('.npz','.csv','.json')}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input-run',type=Path,default=Path('runs/pattern_validation/prbs13q_shared'))
    parser.add_argument('--output',type=Path,default=Path('runs/smooth_eye_comparison'))
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    if not (args.input_run/'waveform.npz').exists():parser.error('Create the source first with scripts/pattern_demo.py, or provide --input-run')
    before=hashes(args.input_run);snapshot,data=load_saved(args.input_run)
    settings=PlotSettings(view='2UI eye',eye_rendering='Smooth Eye',max_traces=300,time_bins_per_ui=min(64,snapshot.config.samples_per_ui),
        amplitude_bins=96,lane_end=len(snapshot.config.levels)-1,selection='lane',lane_start=0,display_phase=.073,reference_lines=False)
    record=RunRecord('saved_comparison','saved_comparison',snapshot,settings,str(out),'complete',now(),now(),data)
    products={};raw_reference=None;timings={}
    for factor in (2,4):
        f=Figure(figsize=(9,5),dpi=150);FigureCanvasAgg(f)
        started=time.perf_counter();raw=render_run(f,record,replace(settings,supersampling=factor));f.canvas.draw()
        timings[f'{factor}x_total_seconds']=time.perf_counter()-started
        meta=f._eye_render_metadata
        if not meta["displayed_traces"]:parser.error("Selected saved run has no 0-to-top transition for this comparison")
        if raw_reference is None:raw_reference=raw
        else:
            for key in raw:np.testing.assert_array_equal(raw[key],raw_reference[key])
        intensity=np.ma.filled(f.axes[0].images[0].get_array(),0).copy()
        products[f'{factor}x']=dict(intensity=intensity,metadata=meta)
        f.savefig(out/f'eye_2ui_smooth_{factor}x.png',metadata={'Description':json.dumps(meta)})
        f.clear()
    # Native antialiased saved polylines are the current trace-rendering baseline.
    meta=dict(products['2x']['metadata']);width,height=meta['display_grid'];limits=meta['amplitude_limits'];rows=meta['display_row_ids']
    eye=extract_eye(data.waveform,2,phase_ui=settings.display_phase)
    paths=(sample_window(data.waveform,float(eye.source_start_indices[row]),2) for row in rows)
    started=time.perf_counter();native=accumulate_coverage(paths,2,limits,width,height,1,line_width=meta["line_width_grid_pixels"])/max(1,len(rows))
    timings['native_coverage_seconds']=time.perf_counter()-started
    products['native']=dict(intensity=native,metadata=dict(meta,eye_rendering='Current saved-sample trace drawing',supersampling=1,exact_connector_traces=0,saved_sample_traces=len(rows)))
    f=Figure(figsize=(9,5),dpi=150);FigureCanvasAgg(f);raw=render_run(f,record,settings)
    f.axes[0].images[0].set_data(np.ma.masked_equal(native,0))
    f.axes[0].set_title(f'Current saved-sample trace drawing (native) · {len(rows)} / {meta["eligible_traces"]} traces\nDisplay phase {settings.display_phase:g} UI; same final-pixel stroke width and intensity scale')
    f.savefig(out/'eye_2ui_current_traces.png');f.clear()
    f=Figure(figsize=(9,5),dpi=150);FigureCanvasAgg(f)
    raw=render_run(f,record,replace(settings,eye_rendering='Raw Counts'))
    for key in raw:np.testing.assert_array_equal(raw[key],raw_reference[key])
    f.savefig(out/'eye_2ui_raw_counts.png')
    # The previous density-color interpolation is a separate histogram reference.
    f.axes[0].images[0].set_interpolation('bilinear');f.axes[0].images[0].set_interpolation_stage('rgba')
    f.axes[0].set_title('Previous interpolated histogram display (reference only)\nAll eligible numerical samples; count intensity is not trace coverage')
    f.savefig(out/'eye_2ui_previous_density.png');f.clear()
    np.savez_compressed(out/'raw_reference.npz',**raw_reference)
    # Identical source coordinates, colormap, normalization and final grids.
    from dual_tail_characterization.lane_parameters import effective_parameters
    chosen=next(row for row in effective_parameters(snapshot) if row['start']==0 and row['end']==len(snapshot.config.levels)-1)
    center=chosen['center']-settings.display_phase
    amplitude_mid=(snapshot.config.levels[0]+snapshot.config.levels[-1])/2
    amplitude_span=snapshot.config.levels[-1]-snapshot.config.levels[0]
    zoom=Figure(figsize=(12,4),dpi=160);FigureCanvasAgg(zoom)
    for i,key in enumerate(('native','2x','4x'),1):
        ax=zoom.add_subplot(1,3,i)
        ax.imshow(np.ma.masked_equal(products[key]['intensity'],0),origin='lower',extent=(0,2,*limits),aspect='auto',
            cmap='gray',norm=LogNorm(vmin=1e-4,vmax=1),interpolation='nearest',resample=False)
        ax.set_facecolor('black');ax.set(xlim=(center-.06,center+.07),ylim=(amplitude_mid-.1*amplitude_span,amplitude_mid+.1*amplitude_span),xlabel='Relative time [UI]',ylabel='Amplitude',title=key+' steep-crossing close-up')
    zoom.tight_layout();zoom.savefig(out/'steep_crossing_comparison.png');zoom.clear()
    # Full-population display-limit benchmark (first 300) at the same figure size.
    for factor in (2,4):
        f=Figure(figsize=(9,5),dpi=150);FigureCanvasAgg(f)
        benchmark=replace(settings,selection='full',supersampling=factor)
        started=time.perf_counter();render_run(f,record,benchmark);f.canvas.draw()
        timings[f'{factor}x_300_trace_redraw_seconds']=time.perf_counter()-started
        timings[f'{factor}x_coverage_seconds']=f._eye_render_metadata['coverage_seconds']
        started=time.perf_counter();render_run(f,record,benchmark);f.canvas.draw()
        timings[f'{factor}x_cached_redraw_seconds']=time.perf_counter()-started;f.clear()
    after=hashes(args.input_run);assert before==after
    np.savez_compressed(out/'display_intensity_only.npz',native=native,two=products['2x']['intensity'],four=products['4x']['intensity'])
    report=dict(input_run=str(args.input_run.resolve()),source_files_unchanged=before==after,source_hashes=before,
        numerical_histograms_identical=True,settings=settings.__dict__,trace_renderings={key:value['metadata'] for key,value in products.items()},
        timings=timings,relative_intensity_rmse_2x_4x=float(np.sqrt(np.mean((products['2x']['intensity']-products['4x']['intensity'])**2))),
        measurement_status='No measurements rerun. Existing CSV/NPZ/JSON files hash-identical; EH/EW unavailable in this backend, no new estimator introduced.',
        note='All trace comparisons use the identical first eligible subset, phase, limits, figure size, grayscale map, fixed log intensity scale and one-pixel strokes. Raw/previous histograms use all eligible numerical samples and represent a different quantity.')
    (out/'comparison.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(timings,indent=2))

if __name__=='__main__':main()
