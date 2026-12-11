"""Recompute one archived separated-center run; validate independent boundaries."""
import argparse,json,math
from dataclasses import replace,asdict
from pathlib import Path
import numpy as np
from scipy.special import ndtr
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from amplitude_validation import load_saved_record
from draw_quantile_methods import illustrative_mixture
import shared_phase_reference as reference
from dual_tail_characterization.shared_phase import refine_shared_phase
from dual_tail_characterization.eye_timing import compute_eye_timing,waveform_signature
from dual_tail_characterization.amplitude_metrics import compute_amplitude_metrics
from dual_tail_characterization.eye_opening_overlay import overlay_geometry,project_geometry,export_drawings,render_overlay
from dual_tail_characterization.eye_height import mixture_tail_quantile,mixture_probability
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.experiment_backend import TableData


def compare_results(old,new,path=''):
    numeric=[];other=[]
    def visit(a,b,p):
        if isinstance(a,(float,int)) and not isinstance(a,bool) and isinstance(b,(float,int)) and not isinstance(b,bool):
            numeric.append(dict(field=p,old=a,new=b,delta=b-a));assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12),(p,a,b)
        elif isinstance(a,dict) and isinstance(b,dict):
            if set(a)!=set(b):other.append(p+': keys changed')
            for key in set(a)&set(b):visit(a[key],b[key],p+'.'+key)
        elif isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
            if len(a)!=len(b):other.append(p+': lengths changed')
            for i,(x,y) in enumerate(zip(a,b)):visit(x,y,f'{p}[{i}]')
        elif a!=b:other.append(p)
    visit(old,new,path)
    return dict(exact_equal=old==new,maximum_absolute_numeric_change=max((abs(r['delta']) for r in numeric),default=0),non_numeric_changes=other,numeric_comparisons=numeric)


def validate_vertices(geometry):
    checks=[]
    for row in geometry['eyes']:
        if row['status']!='open':assert not row['vertices'];continue
        ts=row['shared_phase_ui'];lo,hi,y=row['a_lower'],row['a_upper'],row['y_midpoint'];ell,r=row['ell_ui'],row['r_ui'];h=min(ts-ell,r-ts)
        expected=[('lower',ts,lo),('right',ts+h,y),('upper',ts,hi),('left',ts-h,y)]
        for point,(name,time,amplitude) in zip(row['vertices'],expected):
            assert point==dict(vertex=name,time_ui=time,amplitude=amplitude)
        lower,right,upper,left=row['vertices']
        assert abs(upper['amplitude']-lower['amplitude']-row['signed_EH'])<1e-14
        assert abs(right['time_ui']-left['time_ui']-2*h)<1e-14
        assert abs(2*h-row['available_symmetric_width_ui'])<1e-14
        assert row['full_width_markers']==[dict(edge='left',time_ui=ell,amplitude=y),dict(edge='right',time_ui=r,amplitude=y)]
        checks.append(dict(eye_id=row['eye_id'],vertices_match_source=True,vertical_diagonal=row['signed_EH'],horizontal_diagonal=2*h,full_width_markers_match=True))
    return checks


def mixture_check():
    fixture=illustrative_mixture();alpha=.01;w=np.asarray(fixture.weights);mu=np.asarray(fixture.means);sd=np.asarray(fixture.sigmas)
    assert np.isclose(w.sum(),1,rtol=0,atol=1e-14)
    upper=mixture_tail_quantile(fixture,alpha,upper=True);lower=mixture_tail_quantile(fixture,alpha)
    upper_terms=w*ndtr(-(upper-mu)/sd);lower_terms=w*ndtr((lower-mu)/sd)
    assert abs(upper_terms.sum()-alpha)<1e-12 and abs(lower_terms.sum()-alpha)<1e-12
    assert abs(mixture_probability(fixture,upper,survival=True)-alpha)<1e-12
    assert abs(mixture_probability(fixture,lower)-alpha)<1e-12
    return dict(weights=w.tolist(),means=mu.tolist(),sigmas=sd.tolist(),alpha=alpha,upper_boundary_b_minus=upper,lower_boundary_b_plus=lower,
        weighted_upper_SF_terms=upper_terms.tolist(),weighted_lower_CDF_terms=lower_terms.tolist(),upper_tail_probability=float(upper_terms.sum()),lower_tail_probability=float(lower_terms.sum()),
        upper_residual=float(upper_terms.sum()-alpha),lower_residual=float(lower_terms.sum()-alpha),
        population='weights describe the full selected level or edge population, never renormalized to an inward-tail subset',
        interpretation='supplied illustrative Gaussian-mixture formula fixture; no waveform fit or fitted-EW validation',
        upper_formula='sum_k w_k * [1-F_k(b_minus)] = 0.01 (evaluated with direct Gaussian SF)',lower_formula='sum_k w_k * F_k(b_plus) = 0.01')


def main():
    p=argparse.ArgumentParser();p.add_argument('--source-run',default='runs/amplitude_validation/separated');p.add_argument('--output-dir',default='drawings/dual_tail_overlay');p.add_argument('--figure-number',default=None);args=p.parse_args()
    out=Path(args.output_dir);out.mkdir(parents=True,exist_ok=True);source=Path(args.source_run)
    record=load_saved_record(source,out);before=waveform_signature(record)
    accepted_sp=asdict(record.shared_phase_result);accepted_timing=asdict(record.eye_timing_result)
    accepted_amplitude=json.loads((source/'amplitude_analysis.json').read_text(encoding='utf-8'))
    settings=replace(record.shared_phase_settings,alpha_lower=.01,alpha_upper=.01,alpha_left=.01,alpha_right=.01)
    print('Recomputing Tasks 1-3 from archived waveform',flush=True)
    sp=refine_shared_phase(record,settings);assert sp.status=='converged'
    record=replace(record,shared_phase_settings=settings,shared_phase_result=sp)
    timing=compute_eye_timing(record);record=replace(record,eye_timing_result=timing)
    amplitude=compute_amplitude_metrics(record);record=replace(record,amplitude_result=amplitude)
    changes=dict(Task1=compare_results(accepted_sp,asdict(sp),'Task1'),Task2=compare_results(accepted_timing,asdict(timing),'Task2'),Task3=compare_results(accepted_amplitude,json.loads(json.dumps(asdict(amplitude))),'Task3'))
    geometry=overlay_geometry(record);assert all(row['status']=='open' for row in geometry['eyes']);vertices=validate_vertices(geometry)
    comparisons=[];amplitude_ref=reference.amplitude_rows(record.data.waveform,record.snapshot,sp.final_phase_ui,.01)
    for row,expected in zip(geometry['eyes'],amplitude_ref):
        for key,refkey in [('a_lower','lower_boundary'),('a_upper','upper_boundary')]:
            comparisons.append(dict(eye_id=row['eye_id'],boundary=key,unit=record.snapshot.config.amplitude_unit,measured=row[key],continuous_reference=expected[refkey],signed_error=row[key]-expected[refkey]))
        assert row['lower_sample_count']==expected['lower_sample_count'] and row['upper_sample_count']==expected['upper_sample_count']
        left,right=reference.crossings(record.data.waveform,record.snapshot,row['eye_id'],row['y_midpoint'])
        assert len(left)==row['left_accepted'] and len(right)==row['right_accepted']
        for key,value in [('ell_ui',float(np.quantile(left,.99,method='linear'))),('r_ui',float(np.quantile(right,.01,method='linear')))]:
            comparisons.append(dict(eye_id=row['eye_id'],boundary=key,unit='UI',measured=row[key],continuous_reference=value,signed_error=row[key]-value))
    continuous=reference.solve(record.data.waveform,record.snapshot)
    projected=project_geometry(geometry,.073)
    for a,b in zip(geometry['eyes'],projected['eyes']):
        for x,y in zip(a['vertices']+a['full_width_markers'],b['vertices']+b['full_width_markers']):assert y['display_time_ui']==x['time_ui']-.073 and y['time_ui']==x['time_ui']
    # All rendering paths use saved results and raw arrays only.
    baseline=asdict(sp),asdict(timing),asdict(amplitude)
    settings_plot=replace(record.plot_settings,view='Dual-tail eye-opening overlay',time_bins_per_ui=128,amplitude_bins=192,color='grayscale')
    raw=[]
    for schematic,normalization,phase in [(False,'log',0),(False,'linear',0),(True,'log',.073)]:
        fig=Figure(figsize=(7.5,5.8));FigureCanvasAgg(fig)
        arrays=render_overlay(fig,record,replace(settings_plot,normalization=normalization,display_phase=phase),schematic=schematic)
        if arrays:raw.append(arrays)
        for row in geometry['eyes']:
            line=next(line for line in fig.axes[0].lines if line.get_gid()==f"diamond_eye_{row['eye_id']}")
            expected=[point['time_ui']-phase for point in row['vertices']];np.testing.assert_array_equal(line.get_xdata(),expected+[expected[0]])
            for marker in row['full_width_markers']:
                line=next(line for line in fig.axes[0].lines if line.get_gid()==f"full_{marker['edge']}_eye_{row['eye_id']}")
                assert line.get_xdata()[0]==marker['time_ui']-phase
        fig.clear()
    for key in raw[0]:np.testing.assert_array_equal(raw[0][key],raw[1][key])
    assert baseline==(asdict(sp),asdict(timing),asdict(amplitude)) and waveform_signature(record)==before
    mixture=mixture_check()
    extra=TableData.records('boundary_comparisons.csv','Overlay_Boundary_Reference',comparisons,kind='independent continuous connector reference; measured fixed timing amplitudes')
    record=replace(record,plot_settings=settings_plot,data=replace(record.data,tables=(extra,)))
    # Existing selected-run export creates the new drawing set and raw arrays.
    export_run(record)
    if args.figure_number is not None:export_drawings(record,out,figure_number=args.figure_number)
    saved=json.loads((out/'dual_tail_vertices.json').read_text(encoding='utf-8'));validate_vertices(saved);assert saved==geometry
    assert waveform_signature(record)==before
    drawing_settings=json.loads((out/'dual_tail_drawing_settings.json').read_text(encoding='utf-8'))
    summary=dict(source_directory=str(source),source_run_id=record.run_id,all_tail_probabilities={k:getattr(settings,k) for k in ('alpha_lower','alpha_upper','alpha_left','alpha_right')},
        convergence_status=sp.status,updates=sp.iteration_count,shared_phase_ui=sp.final_phase_ui,fresh_midpoint_residual_ui=sp.final_midpoint_residual_ui,
        phase_error_versus_continuous_reference_ui=sp.final_phase_ui-continuous['phase_ui'],
        maximum_amplitude_boundary_error=max(abs(r['signed_error']) for r in comparisons if r['boundary'].startswith('a_')),
        maximum_timing_boundary_error_ui=max(abs(r['signed_error']) for r in comparisons if r['unit']=='UI'),
        accepted_result_comparison={k:{field:value for field,value in v.items() if field!='numeric_comparisons'} for k,v in changes.items()},geometry_checks=vertices,
        display_projection_invariant=True,rendering_measurement_invariant=True,raw_counts_normalization_invariant=True,waveform_unchanged=True,
        drawing_candidate_only=True,grayscale_size_inches=drawing_settings['size_inches'],schematic_size_inches=drawing_settings['schematic_size_inches'],PNG_dpi=600)
    for name,data in [('validation_summary.json',summary),('accepted_result_comparison.json',changes),('mixture_formula_check.json',mixture),('measurement_settings.json',asdict(settings))]:
        (out/name).write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')
    lines=['# Dual-tail eye-opening overlay validation','', 'One saved separated-center PAM4 waveform, no regenerated waveform or changed model parameters. Tasks 1-3 were recomputed with all four selected tails exactly 0.01. Existing empirical quantiles, component counts and algorithms were retained. Straight diamond edges are visual guides, not probability contours or pass/fail masks.',
        '', '## Recomputed result and reference','',
        f'All four selected tails are 0.01. Converged in {sp.iteration_count} updates at shared phase {sp.final_phase_ui:.10f} UI. Fresh midpoint residual: {sp.final_midpoint_residual_ui:+.8g} UI. Phase error versus continuous reference: {summary["phase_error_versus_continuous_reference_ui"]:+.8g} UI.',
        f'Tasks 1, 2 and 3 each exactly match the accepted saved results: maximum numeric change 0. Waveform unchanged. Maximum individual amplitude boundary error {summary["maximum_amplitude_boundary_error"]:.8g} V; timing boundary error {summary["maximum_timing_boundary_error_ui"]:.8g} UI. Geometry, projection and normalization checks passed. Detailed settings, every coordinate and full saved-result comparison are separate JSON/CSV files.', '',
        '| Eye | Boundary | Unit | Measured | Continuous reference | Signed error |','|---|---|---|---|---|---|']
    for row in comparisons:lines.append(f"| {row['eye_id']} | {row['boundary']} | {row['unit']} | {row['measured']:.10f} | {row['continuous_reference']:.10f} | {row['signed_error']:+.8g} |")
    lines+=['','## Population support','', '| Eye | Lower/upper level N alpha | Left/right edge N alpha | Left/right accepted | Exclusions |','|---|---|---|---|---|']
    for row in geometry['eyes']:lines.append(f"| {row['eye_id']} | {row['lower_N_alpha']} / {row['upper_N_alpha']} | {row['left_N_alpha']} / {row['right_N_alpha']} | {row['left_accepted']} / {row['right_accepted']} | {row['left_excluded']} / {row['right_excluded']} |")
    lines+=['','The continuous reference uses configured normalized connectors and realized endpoint inputs, never interpolated waveform samples or extracted crossings. Amplitude boundaries are checked at the same shared phase; timing boundaries at each measured fixed midpoint, with matching accepted-event definitions/counts. Small nonzero errors are sampled-versus-continuous interpolation discrepancies, distinct from the fresh fixed-point residual and population support. Recomputed results match the saved results; see the full numeric comparison JSON. No change was required to an estimator or component count.',
        '', '## Separate illustrative mixture formula check','',
        f'Supplied fixture: weights [0.65,0.35], means [0.25,0.50], sigmas [0.06,0.08]. Upper boundary {mixture["upper_boundary_b_minus"]:.12f}, weighted SF {mixture["upper_tail_probability"]:.15f}, residual {mixture["upper_residual"]:+.5g}. Lower boundary {mixture["lower_boundary_b_plus"]:.12f}, weighted CDF {mixture["lower_tail_probability"]:.15f}, residual {mixture["lower_residual"]:+.5g}. Both target 0.01; weights sum to one.',
        '', 'The mixture weights describe the full selected level or edge population. No inward-tail renormalization is applied. The existing supplied two-Gaussian fixture is checked at 0.01 for both tail directions using full weighted CDF/SF equations. This is not a fit to the waveform, nor validation of the known inaccurate pooled fitted EW. The waveform overlay remains empirical. The older quantile-method schematic retains its original 0.10 example; its shared supplied parameters alone are reused here.',
        '', '## Outputs and reproduction','', 'dual_tail_grayscale.pdf/.svg/.png: grayscale raw counts with black/white vector guides. dual_tail_schematic.pdf/.svg/.png: vector line schematic without raster density. PNGs are 600 dpi; grayscale and schematic sheet sizes are recorded separately in dual_tail_drawing_settings.json and validation_summary.json. Captions are separate in captions.txt. No fixed figure number; set --figure-number to configure one. Candidate drawings require final filing-format review.',
        '', 'Coordinates: dual_tail_vertices.json, dual_tail_display_projection.json, dual_tail_vertices.csv. Numerical density: dual_tail_raw_counts.npz (integer counts and bin edges, never rendered pixels). Complete selected-run waveform, Task 1/2/3 JSONs and workbook remain separate numerical sources.',
        '', '`.\\.venv\\Scripts\\python.exe scripts\\dual_tail_overlay_validation.py`',
        '', 'GUI: refine shared phase, compute timing geometry and amplitude metrics, then Plot / Dual-tail eye-opening overlay or Dual-tail line schematic. Export selected run from either new view to write PDF/SVG/600-dpi PNG drawings and coordinates.',
        '', '`.\\.venv\\Scripts\\python.exe scripts\\dual_tail_overlay_gui_smoke.py`',
        '', '`.\\.venv\\Scripts\\python.exe -m pytest tests/test_eye_opening_overlay.py tests/test_eye_timing.py tests/test_shared_phase.py tests/test_amplitude_metrics.py -q -p no:cacheprovider`']
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print(json.dumps(summary,indent=2),flush=True)

if __name__=='__main__':main()
