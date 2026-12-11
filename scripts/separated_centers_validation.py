"""One controlled lane-shift example; previous validation directories untouched."""
import argparse,json
from dataclasses import asdict,replace
from pathlib import Path
import numpy as np
import shared_phase_reference as reference
from dual_tail_characterization.experiment_config import separated_centers_preset
from dual_tail_characterization.experiment_backend import generate_experiment,TableData
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.shared_phase import refine_shared_phase
from dual_tail_characterization.eye_timing import compute_eye_timing,geometry
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.lane_parameters import effective_parameters
from dual_tail_characterization.lane_connector import connector


def reference_rows(w,snapshot,eyes,phase):
    comparisons=[];classes=[];brackets=[];centers=[]
    ids=w.symbol_indices;a,b=ids[:-1],ids[1:]
    for eye in eyes:
        j=eye['eye_id'];amplitude=eye.get('decision_amplitude',eye.get('y_center'))
        left,right=reference.crossings(w,snapshot,j,amplitude)
        segments=np.flatnonzero((np.minimum(a,b)<=j)&(np.maximum(a,b)>j))
        selected=[segments[segments<len(ids)-2],segments[segments>=1]]
        boundaries=[]
        for side,times,segs,p in zip(('left','right'),(left,right),selected,(.99,.01)):
            if 'left_accepted' in eye:assert len(times)==eye[side+'_accepted']
            q=float(np.quantile(times,p,method='linear'));boundaries.append(q)
            order=np.argsort(times,kind='stable');h=(len(times)-1)*p
            for rank in sorted(set((int(np.floor(h)),int(np.ceil(h))))):
                idx=order[rank];segment=int(segs[idx])
                brackets.append(dict(eye_id=j,edge=side,probability=p,rank_zero_based=rank,source_segment=segment,
                    transition_class=f'{a[segment]}->{b[segment]}',continuous_crossing_ui=float(times[idx]),boundary_ui=q,
                    convention='NumPy linear; bracketing events, not discrete inverse'))
            for aa,bb in sorted(set(zip(a[segs],b[segs]))):
                mask=(a[segs]==aa)&(b[segs]==bb);values=times[mask]
                classes.append(dict(eye_id=j,edge=side,transition_class=f'{aa}->{bb}',direction='rising' if bb>aa else 'falling',
                    accepted_count=len(values),accepted_share=len(values)/len(times),reference_min_ui=float(values.min()),reference_median_ui=float(np.median(values)),reference_max_ui=float(values.max())))
        expected=geometry(*boundaries,phase,snapshot.config.symbol_period);centers.append(expected['independent_center_ui'])
        if 'decision_amplitude' in eye:
            for key,value in expected.items():
                if key.endswith('_ui') and value is not None:
                    comparisons.append(dict(eye_id=j,quantity=key,measured=eye[key],continuous_reference=value,signed_error=eye[key]-value))
    return dict(centers_ui=centers,classes=classes,brackets=brackets,comparisons=comparisons)


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='runs/separated_eye_centers');args=p.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True);snap=separated_centers_preset()
    r=RunRecord('pam4_separated_centers','controlled-lane-shifts',snap,PlotSettings(view='2UI eye',max_traces=100,time_bins_per_ui=128),str(out),'complete','validation',data=generate_experiment(snap))
    w=r.data.waveform;before=w.final.copy()
    baseline=Path('runs/shared_phase_validation/symmetric/waveform.npz')
    if baseline.exists():
        with np.load(baseline) as old:
            for key in ('symbol_indices','symbol_endpoint_values','endpoint_standard_normals'):np.testing.assert_array_equal(getattr(w,key),old[key])
    lane_rows=effective_parameters(snap)
    assert all(abs(row['phase_shift'])<=.06 and row['kappa']==10 for row in lane_rows)
    for row in lane_rows:
        assert connector(0.,row['kappa'],row['center'])==0 and connector(1.,row['kappa'],row['center'])==1
        assert connector(row['center'],row['kappa'],row['center'])==.5
    # The shared endpoints lie on saved vertices at 128 samples/UI.
    vertices=np.rint((w.symbol_centers-w.time[0])/snap.config.symbol_period*snap.config.samples_per_ui).astype(int)
    np.testing.assert_allclose(w.final[vertices],w.symbol_endpoint_values,atol=2e-12,rtol=0)
    sp=refine_shared_phase(r);assert sp.status=='converged' and sp.center_eye_id==sp.final_min_eye_id==1
    r=replace(r,shared_phase_settings=sp.settings,shared_phase_result=sp)
    timing=compute_eye_timing(r);assert timing.status=='available'
    measured=np.array([row['independent_center_ui'] for row in timing.rows]);assert np.all(np.diff(measured)>.005)
    assert all(row['amplitude_EH']>0 and row['full_width_ui']>0 for row in timing.rows)
    ref=reference_rows(w,snap,timing.rows,sp.final_phase_ui)
    initial_snap=separated_centers_preset(initial=True);initial_sp=reference.solve(w,initial_snap)
    initial=reference_rows(w,initial_snap,initial_sp['rows'],initial_sp['phase_ui'])
    (out/'initial_assignment_config.json').write_text(initial_snap.snapshot_json,encoding='utf-8')
    (out/'initial_assignment_reference.json').write_text(json.dumps(initial,indent=2),encoding='utf-8')
    final_sp_ref=reference.solve(w,snap)
    for row in timing.rows:
        assert row['left_excluded']==row['right_excluded']==0
        assert row['left_quality_status']==row['right_quality_status']=='valid'
        assert abs(row['left_margin_ui']+row['right_margin_ui']-row['full_width_ui'])<1e-14
        assert abs(row['signed_symmetric_width_ui']-row['full_width_ui']+2*abs(row['timing_offset_ui']))<1e-14
    assert abs(timing.rows[1]['timing_offset_ui']-sp.final_midpoint_residual_ui)<1e-13
    for entry in timing.skew:
        reverse=next(v for v in timing.skew if v['eye_i']==entry['eye_j'] and v['eye_j']==entry['eye_i'])
        assert entry['timing_offset_ui']==-reverse['timing_offset_ui']
        expected=ref['centers_ui'][entry['eye_i']]-ref['centers_ui'][entry['eye_j']]
        ref['comparisons'].append(dict(eye_id=f"{entry['eye_i']}-{entry['eye_j']}",quantity='pairwise_offset_ui',measured=entry['timing_offset_ui'],continuous_reference=expected,signed_error=entry['timing_offset_ui']-expected))
    maximum=max(abs(v['signed_error']) for v in ref['comparisons'] if v['quantity'] in ('ell_ui','r_ui'));assert maximum<1e-4
    assert np.min(np.diff(measured))>20*maximum
    extra=tuple(TableData.records(file,sheet,rows,kind='independent continuous connector validation') for file,sheet,rows in [
        ('reference_comparison.csv','Timing_Reference_Comparison',ref['comparisons']),('reference_classes.csv','Timing_Reference_Classes',ref['classes']),
        ('boundary_controlling_events.csv','Boundary_Controlling_Events',ref['brackets']),('initial_boundary_events.csv','Initial_Boundary_Events',initial['brackets'])])
    r=replace(r,eye_timing_result=timing,data=replace(r.data,tables=r.data.tables+extra));export_run(r)
    np.testing.assert_array_equal(before,w.final)
    summary=dict(status=sp.status,updates=sp.iteration_count,retained_eye=sp.center_eye_id,final_min_eye=sp.final_min_eye_id,
        shared_phase_ui=sp.final_phase_ui,fresh_midpoint_residual_ui=sp.final_midpoint_residual_ui,
        phase_error_versus_continuous_reference_ui=sp.final_phase_ui-final_sp_ref['phase_ui'],initial_reference_centers_ui=initial['centers_ui'],
        measured_centers_ui=measured.tolist(),reference_centers_ui=ref['centers_ui'],maximum_individual_boundary_error_ui=maximum,
        adjacent_separations_ui=np.diff(measured).tolist(),center_spread_ui=timing.center_spread_ui,rows=list(timing.rows),skew=list(timing.skew))
    (out/'validation_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    (out/'independent_reference.json').write_text(json.dumps(ref,indent=2),encoding='utf-8')
    lines=['# Controlled PAM4 separated eye centers','',
        'Only lane midpoint shifts change from Task 1 symmetric: seed 123, 16,000 symbols, 128 samples/UI, kappa 10, levels [0,1,2,3] V, endpoint sigmas [0.045,0.07,0.07,0.045] V. Symbol labels, realized endpoint amplitudes and endpoint normals match the saved symmetric run exactly. Connector endpoints remain exact, and saved waveform vertices agree with shared endpoints. Negative midpoint shifts move transitions earlier; positive shifts later, since the normalized connector reaches half amplitude at u=0.5+shift.',
        '', '## Targeted assignment','',
        'The requested initial four shifts do not separate the centers: the outer 1% boundaries are controlled by unchanged 3→0 and 0→3 events. One targeted revision adds four shifts: 0→2 −0.06, 1→3 +0.06, 3→0 −0.02, 0→3 +0.06 UI. The original 0↔1 −0.03 and 2↔3 +0.03 assignments remain. Every other lane stays at zero. No broad sweep was performed. Full final lane table: configured_lanes.csv; initial configuration and continuous-reference diagnostics are saved separately.',
        '',f'Converged in {sp.iteration_count} updates, retained/minimum eye 1; shared phase {sp.final_phase_ui:.10f} UI. Fresh midpoint residual {sp.final_midpoint_residual_ui:+.8g} UI; phase error versus continuous reference {summary["phase_error_versus_continuous_reference_ui"]:+.8g} UI.',
        '', '| Eye | Measured center UI | Reference center UI | Offset UI | EH V | Full width UI | Left margin UI | Right margin UI | Signed symmetric UI |',
        '|---|---|---|---|---|---|---|---|---|']
    for row,center in zip(timing.rows,ref['centers_ui']):lines.append(f"| {row['eye_id']} | {row['independent_center_ui']:.9f} | {center:.9f} | {row['timing_offset_ui']:+.9f} | {row['amplitude_EH']:.7f} | {row['full_width_ui']:.9f} | {row['left_margin_ui']:.9f} | {row['right_margin_ui']:.9f} | {row['signed_symmetric_width_ui']:.9f} |")
    lines+=['','## Individual boundaries','', '| Eye | Edge | Measured UI | Reference UI | Error UI | Controlling classes (linear-quantile brackets) |','|---|---|---|---|---|---|']
    for row in ref['comparisons']:
        if row['quantity'] not in ('ell_ui','r_ui'):continue
        side='left' if row['quantity']=='ell_ui' else 'right';labels=sorted({v['transition_class'] for v in ref['brackets'] if v['eye_id']==row['eye_id'] and v['edge']==side})
        lines.append(f"| {row['eye_id']} | {side} | {row['measured']:.9f} | {row['continuous_reference']:.9f} | {row['signed_error']:+.8g} | {', '.join(labels)} |")
    lines+=['','## Counts and timing offsets','', '| Eye | Left accepted / eligible | Right accepted / eligible | Left Nα | Right Nα | Excluded |','|---|---|---|---|---|---|']
    for row in timing.rows:lines.append(f"| {row['eye_id']} | {row['left_accepted']} / {row['left_eligible']} | {row['right_accepted']} / {row['right_eligible']} | {row['left_N_alpha']} | {row['right_N_alpha']} | 0 |")
    lines+=['','Signed matrix Sij=ti−tj in UI (rows i, columns j):','', '```',str(measured[:,None]-measured[None,:]),'```',f'Complete-device center spread: {timing.center_spread_ui:.9f} UI.',
        '', 'All geometry identities, pairwise antisymmetry and retained-eye fresh residual agree. Reference errors compare individual sampled/interpolated boundaries with independent continuous crossings at the same fixed decision amplitudes and accepted event definitions. Configured lane midpoint shifts are not eye-center offsets. No per-eye amplitude/phase iteration or estimator change was introduced.',
        '', 'The previous orange dotted lines near 0.5/1.5 UI came from segment + effective lane center − display phase in experiment_plotting.py. They mark configured transition midpoints, not eye centers. They are omitted whenever a current 2UI timing geometry overlay is present. Every Eye i center line uses exported independent_center_ui minus display_phase. The separate eye_center_offsets.png has zero at the shared phase.',
        '', 'The configured steepness kappa remains 10. The existing rational phase mapping makes the derived midpoint derivative depend on the shifted center; configured_lanes.csv records those derived slopes. Only phase_shift fields are edited.',
        '', '## Reproduction','', '` .\\.venv\\Scripts\\python.exe scripts\\separated_centers_validation.py`','',
        'GUI: `run_gui.bat` → General preset “PAM4 separated eye centers” → Generate → Shared Phase → Refine shared phase → Compute eye timing geometry → 2UI eye / Eye Center Offsets → Export. Load gui_config.json to reproduce the exact saved configuration. Previous validation directories are untouched.']
    lines+=['', 'Real GUI smoke: `.\\.venv\\Scripts\\python.exe scripts\\separated_centers_gui_smoke.py`', '', 'Focused regressions: `.\\.venv\\Scripts\\python.exe -m pytest tests/test_separated_centers.py tests/test_eye_timing.py tests/test_shared_phase.py tests/test_lane_connector.py -q -p no:cacheprovider`']
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print(json.dumps({k:v for k,v in summary.items() if k not in ('rows','skew')},indent=2))

if __name__=='__main__':main()
