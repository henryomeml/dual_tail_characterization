"""All-eye boundary-first validation using independently inverted connectors."""
import argparse,json
from dataclasses import asdict,replace
from pathlib import Path
import numpy as np
from shared_phase_validation import snapshot
import shared_phase_reference as reference
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.shared_phase import refine_shared_phase
from dual_tail_characterization.eye_timing import compute_eye_timing,geometry
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='runs/eye_timing_validation');args=p.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True);comparisons=[];summaries=[]
    for name,asym in [('symmetric',False),('asymmetric',True)]:
        print(name,flush=True);snap=snapshot(asym)
        r=RunRecord(name,'timing-validation',snap,PlotSettings(max_traces=60,time_bins_per_ui=64),str(out/name),'complete','validation',data=generate_experiment(snap))
        before=r.data.waveform.final.copy()
        saved=Path('runs/shared_phase_validation')/name/'waveform.npz'
        if saved.exists():
            with np.load(saved) as prior:
                for key in ('time','final','symbol_indices','symbol_endpoint_values'):np.testing.assert_array_equal(getattr(r.data.waveform,key),prior[key])
        # Reproduce exactly Task 1's saved source and final result, with source binding.
        previous=Path('runs/shared_phase_validation')/name/'shared_phase_analysis.json'
        sp=refine_shared_phase(r);assert sp.status=='converged'
        if previous.exists():
            old=json.loads(previous.read_text());assert sp.final_phase_ui==old['final_phase_ui']
        r=replace(r,shared_phase_result=sp,shared_phase_settings=sp.settings)
        result=compute_eye_timing(r);assert result.status=='available'
        refs={}
        assert all(v['status']=='available' for v in result.rows)
        for row in result.rows:
            left,right=reference.crossings(r.data.waveform,snap,row['eye_id'],row['decision_amplitude'])
            assert len(left)==row['left_accepted'] and len(right)==row['right_accepted']
            assert row['left_exclusion_rate']==row['right_exclusion_rate']==0
            ell=float(np.quantile(left,1-sp.settings.alpha_left,method='linear'));rr=float(np.quantile(right,sp.settings.alpha_right,method='linear'))
            expected=geometry(ell,rr,sp.final_phase_ui,snap.config.symbol_period);refs[row['eye_id']]=expected
            for key in ['ell_ui','r_ui','independent_center_ui','full_width_ui','left_margin_ui','right_margin_ui','signed_symmetric_width_ui','available_symmetric_width_ui','timing_offset_ui']:
                comparisons.append(dict(case=name,eye_id=row['eye_id'],quantity=key,measured=row[key],continuous_reference=expected[key],signed_error=row[key]-expected[key]))
            assert abs(row['left_margin_ui']+row['right_margin_ui']-row['full_width_ui'])<1e-14
            assert abs(row['signed_symmetric_width_ui']-row['full_width_ui']+2*abs(row['timing_offset_ui']))<1e-14
        for skew in result.skew:
            i,j=skew['eye_i'],skew['eye_j'];expected=refs[i]['independent_center_ui']-refs[j]['independent_center_ui']
            comparisons.append(dict(case=name,eye_id=f'{i}-{j}',quantity='pairwise_offset_ui',measured=skew['timing_offset_ui'],continuous_reference=expected,signed_error=skew['timing_offset_ui']-expected))
            reverse=next(v for v in result.skew if v['eye_i']==j and v['eye_j']==i)
            assert skew['timing_offset_ui']==-reverse['timing_offset_ui']
        assert max(abs(v['signed_error']) for v in comparisons if v['case']==name and v['quantity'] in ('ell_ui','r_ui'))<1e-4
        retained=result.rows[sp.center_eye_id]['timing_offset_ui']
        assert abs(retained-sp.final_midpoint_residual_ui)<1e-13
        ref_phase=reference.solve(r.data.waveform,snap)['phase_ui']
        summaries.append(dict(case=name,shared_phase_ui=sp.final_phase_ui,fresh_midpoint_residual_ui=sp.final_midpoint_residual_ui,
            phase_error_versus_continuous_reference_ui=sp.final_phase_ui-ref_phase,center_spread_ui=result.center_spread_ui,
            centers_ui=[v['independent_center_ui'] for v in result.rows],offsets_ui=[v['timing_offset_ui'] for v in result.rows],
            maximum_boundary_error_ui=max(abs(v['signed_error']) for v in comparisons if v['case']==name and v['quantity'] in ('ell_ui','r_ui')),
            left_accepted=[v['left_accepted'] for v in result.rows],right_accepted=[v['right_accepted'] for v in result.rows],excluded=0))
        r=replace(r,eye_timing_result=result);export_run(r)
        np.testing.assert_array_equal(before,r.data.waveform.final)
    # Distinguishable offsets are judged against independent boundary interpolation errors.
    assert summaries[-1]['center_spread_ui']>4*summaries[-1]['maximum_boundary_error_ui'], 'Add one controlled lane-shift case if offsets cannot be resolved'
    tables=[RunTable.from_records('boundary_comparison.csv','Boundary_Comparison',comparisons),RunTable.from_records('validation_summary.csv','Validation_Summary',summaries)]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    (out/'summary.json').write_text(json.dumps(summaries,indent=2),encoding='utf-8')
    lines=['# Independent eye timing geometry validation','',
        'The source configurations and final shared phases reproduce Task 1 exactly. Each independent center is a single midpoint at its fixed Task 1 decision amplitude; no per-eye refinement or EH recalculation is performed.',
        '', '| Case | Shared phase UI | Fresh midpoint residual UI | Phase error versus continuous reference UI | Center spread UI | Maximum individual boundary error UI |',
        '|---|---|---|---|---|---|']
    for s in summaries:lines.append(f"| {s['case']} | {s['shared_phase_ui']:.10f} | {s['fresh_midpoint_residual_ui']:+.5g} | {s['phase_error_versus_continuous_reference_ui']:+.5g} | {s['center_spread_ui']:.8g} | {s['maximum_boundary_error_ui']:.6g} |")
    lines+=['','## Reference and limitations','',
        'The independent closed-form connector inverse uses configured lane parameters and realized shared endpoints, never sampled amplitudes or extracted crossing times. It uses exactly the measured fixed decision amplitudes, transmitted eligibility and finite capture support. All accepted counts reconcile with reference populations; no crossings were excluded. Boundary errors are reported individually in boundary_comparison.csv before derived geometry and pairwise offsets. No errors are inferred solely from width agreement.',
        'The existing asymmetric case has distinguishable eye offsets relative to interpolation error, so no additional shifted case was introduced. Finite populations can also produce offsets in the statistically symmetric example; these are not claimed as systematic device asymmetry. Numerical reference errors describe sampled-connector interpolation, not estimator uncertainty.',
        'Signed geometry identities, pairwise antisymmetry and retained-center fresh residual were verified. Full-device spread is unavailable when any center fails quality checks. Amplitude-closed timing is explicitly diagnostic. Complete-device center spread is a timing offset metric, not distribution skewness.',
        '', '## Reproduction','', '`.\\.venv\\Scripts\\python.exe scripts\\eye_timing_validation.py`',
        '` .\\.venv\\Scripts\\python.exe -m pytest tests/test_eye_timing.py tests/test_shared_phase.py tests/test_eye_width.py tests/test_eye_height.py -q`',
        '` .\\.venv\\Scripts\\python.exe scripts\\eye_timing_gui_smoke.py`',
        'GUI: `run_gui.bat` → generate/load configuration → Shared Phase → Refine shared phase → Compute eye timing geometry → 2UI eye → Export.']
    lines+=['','## Individual boundary errors (measured minus continuous reference, UI)','','| Case | Eye | Left error UI | Right error UI |','|---|---|---|---|']
    for case in ('symmetric','asymmetric'):
        for eye in range(3):
            errors={v['quantity']:v['signed_error'] for v in comparisons if v['case']==case and v['eye_id']==eye}
            lines.append(f"| {case} | {eye} | {errors['ell_ui']:+.8g} | {errors['r_ui']:+.8g} |")
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print(json.dumps(summaries,indent=2))

if __name__=='__main__':main()
