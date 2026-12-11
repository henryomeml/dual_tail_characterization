"""Two targeted shared-phase examples and one sampling-resolution check."""
import argparse,json
from dataclasses import asdict,replace
from pathlib import Path
import numpy as np
from scipy.stats import norm
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.shared_phase import SharedPhaseSettings,refine_shared_phase
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.validation_workbook import RunTable,write_workbook
import shared_phase_reference as independent


def snapshot(asymmetric=False,samples=128,n=16000):
    raw=clear_preset().to_dict();raw['base'].update(n_symbols=n,samples_per_ui=samples,seed=123,amplitude_unit='V')
    for row,sigma in zip(raw['levels'],[.045,.07,.07,.045]):row['sigma']=sigma
    snap=ExperimentConfig.parse(raw)
    if asymmetric:
        draft=LaneDraft(snap)
        for row in draft.rows:row['phase_shift']=.06 if row['end']>row['start'] else .02 if row['end']<row['start'] else 0.
        snap=draft.apply()
    return snap


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='runs/shared_phase_validation');p.add_argument('--symbols',type=int,default=16000);args=p.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    comparisons=[];summaries=[];resolution=[]
    for name,asymmetric,samples in [('symmetric',False,128),('asymmetric',True,128),('asymmetric_resolution',True,256)]:
        print(name,flush=True);snap=snapshot(asymmetric,samples,args.symbols)
        record=RunRecord(name,'t',snap,PlotSettings(time_bins_per_ui=64,max_traces=50),str(out/name),'complete','validation',data=generate_experiment(snap))
        waveform=record.data.waveform.final.copy();result=refine_shared_phase(record);assert result.status=='converged',(name,result.status,result.reason)
        np.testing.assert_array_equal(waveform,record.data.waveform.final)
        reference=independent.solve(record.data.waveform,snap)
        assert result.center_eye_id==reference['center_eye_id']
        for row in result.iterations:
            expected,_=independent.evaluate(record.data.waveform,snap,row['phase_ui'],result.center_eye_id)
            for metric in ['amplitude_lower','amplitude_upper','amplitude_midpoint','EH','ell_ui','r_ui','candidate_phase_ui','midpoint_residual_ui']:
                comparisons.append(dict(case=name,samples_per_ui=samples,iteration=row['iteration'],phase_ui=row['phase_ui'],metric=metric,unit='V' if metric.startswith('amplitude') or metric=='EH' else 'UI',measured=row[metric],continuous_reference=expected[metric],signed_error=row[metric]-expected[metric]))
        initial=next(r for r in result.eyes if r['stage']=='initial' and r['eye_id']==result.center_eye_id);final=next(r for r in result.eyes if r['stage']=='final' and r['eye_id']==result.center_eye_id)
        summary=dict(case=name,samples_per_ui=samples,status=result.status,center_eye_id=result.center_eye_id,final_min_eye_id=result.final_min_eye_id,updates=result.iteration_count,initial_phase_ui=1.,final_phase_ui=result.final_phase_ui,reference_phase_ui=reference['phase_ui'],phase_error_ui=result.final_phase_ui-reference['phase_ui'],final_midpoint_residual_ui=result.final_midpoint_residual_ui,initial_EH=initial['EH'],final_EH=final['EH'],EH_change=final['EH']-initial['EH'],minimum_eye_changes=list(result.minimum_eye_changes))
        if not asymmetric:
            theoretical=1-.14*norm.isf(.01);count=min(initial['lower_sample_count'],initial['upper_sample_count']);se=.07*np.sqrt(.01*.99/count)/norm.pdf(norm.isf(.01))*np.sqrt(2)
            summary.update(known_symmetry_center_ui=1.,Gaussian_endpoint_EH_reference=theoretical,empirical_EH_error=initial['EH']-theoretical,approximate_EH_standard_error=se)
            assert abs(initial['EH']-theoretical)<4*se
            left,right=independent.crossings(record.data.waveform,snap,result.center_eye_id,1.5)
            rng=np.random.default_rng(427);bootstrap=[]
            # Common physical transition draws preserve the two-side dependence.
            for _ in range(160):
                u=rng.choice(left,len(left),replace=True);bootstrap.append((np.quantile(u,.99)+1+np.quantile(u,.01))/2)
            summary['symmetry_phase_bootstrap_SE_ui']=float(np.std(bootstrap,ddof=1))
            assert abs(result.final_phase_ui-1.)<4*summary['symmetry_phase_bootstrap_SE_ui']+.0001
        else:
            assert abs(result.final_phase_ui-1.)>.005
            resolution.append(dict(case=name,samples_per_ui=samples,phase_error_ui=summary['phase_error_ui'],maximum_amplitude_boundary_error_V=max(abs(r['signed_error']) for r in comparisons if r['case']==name and r['metric'] in ['amplitude_lower','amplitude_upper']),maximum_timing_boundary_error_ui=max(abs(r['signed_error']) for r in comparisons if r['case']==name and r['metric'] in ['ell_ui','r_ui'])))
        assert abs(result.final_midpoint_residual_ui)<=result.settings.phase_tolerance_ui
        summaries.append(summary)
        folder=Path(record.output_directory);folder.mkdir(parents=True,exist_ok=True)
        (folder/'independent_reference.json').write_text(json.dumps(reference,indent=2),encoding='utf-8')
        record=replace(record,shared_phase_settings=result.settings,shared_phase_result=result)
        if name!='asymmetric_resolution':export_run(record)
        else:(folder/'shared_phase_analysis.json').write_text(json.dumps(asdict(result),indent=2),encoding='utf-8')
    for key in ('maximum_amplitude_boundary_error_V','maximum_timing_boundary_error_ui'):
        assert resolution[-1][key]<resolution[0][key]
    boundary_summary=[]
    for case in summaries:
        for metric in ['amplitude_lower','amplitude_upper','ell_ui','r_ui','candidate_phase_ui','midpoint_residual_ui']:
            rows=[r for r in comparisons if r['case']==case['case'] and r['metric']==metric]
            boundary_summary.append(dict(case=case['case'],metric=metric,unit=rows[0]['unit'],maximum_absolute_error=max(abs(r['signed_error']) for r in rows),final_signed_error=rows[-1]['signed_error']))
    tables=[RunTable.from_records(filename,sheet,rows) for filename,sheet,rows in [('validation_summary.csv','Validation_Summary',summaries),('reference_comparison.csv','Reference_Comparison',comparisons),('resolution_check.csv','Resolution_Check',resolution),('boundary_validation_summary.csv','Boundary_Validation',boundary_summary)]]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    (out/'summary.json').write_text(json.dumps(dict(cases=summaries,resolution=resolution),indent=2),encoding='utf-8')
    lines=['# Shared-phase targeted validation','', 'Empirical type-7 quantiles, 1% tails, saved-waveform linear amplitude/crossing interpolation; retained center-eye identity; undamped timing-midpoint updates. No waveform regeneration within refinement.','', '| Case | Center / final minimum | Updates | Final phase UI | Continuous reference UI | Phase error versus continuous reference UI | Fresh midpoint residual UI | Initial EH V | Final EH V | Change V |','|---|---|---|---|---|---|---|---|---|---|']
    for r in summaries:lines.append(f"| {r['case']} | {r['center_eye_id']} / {r['final_min_eye_id']} | {r['updates']} | {r['final_phase_ui']:.9f} | {r['reference_phase_ui']:.9f} | {r['phase_error_ui']:+.3g} | {r['final_midpoint_residual_ui']:+.3g} | {r['initial_EH']:.9f} | {r['final_EH']:.9f} | {r['EH_change']:+.9f} |")
    lines+=['','## Independent reference and uncertainty','', 'The separate scripts/shared_phase_reference.py evaluates the normalized continuous tanh/rational-phase connectors directly using configured lane parameters, known realized endpoint amplitudes and transmitted labels. It does not read saved waveform amplitudes, extracted crossings, or refinement helpers. Each phase uses one observation per valid transmitted-symbol label with the same finite capture support. Timing populations use the preceding/following center segments and the same transmitted-label eligibility. NumPy linear/type-7 quantiles are applied to this independently evaluated finite reference population. Continuous crossings use the closed-form inverse rather than sampled interpolation. The reference fixed point is solved independently to 1e-11 UI; numerical inversion/clock arithmetic uncertainty is negligible relative to sample interpolation errors.','', 'The symmetric configuration is symmetric in distribution about common phase 1 UI, with mirrored level sigmas [0.045,0.07,0.07,0.045] V and equal symbol probabilities. Finite random observations need not have an exactly centered empirical midpoint. The initial symbol-center EH is compared separately with its known Gaussian marginal reference and an approximate quantile standard error. A physical-population bootstrap estimates timing-midpoint sampling uncertainty; it preserves the shared left/right transition population.','',json.dumps(summaries[0],indent=2),'', 'The asymmetric example sets rising lanes to +0.06 UI midpoint shift and falling lanes to +0.02 UI; constant lanes stay unshifted. Endpoints are shared and unchanged. A targeted 128-to-256 samples/UI resolution check uses the same symbols and endpoint realizations. Individual amplitude/timing boundaries and candidate updates are checked at every measured iteration in reference_comparison.csv.','',json.dumps(resolution,indent=2),'', 'Valid termination, agreement with the independent reference, and EH change are separate checks. The timing-midpoint procedure does not inherently maximize EH. Final phases/results are stored separately from initial values; unconverged runs retain explicitly labeled last-iterate values.','', 'Reproduce: `./.venv/Scripts/python.exe scripts/shared_phase_validation.py`. GUI: `./run_gui.bat`, selected saved run -> Shared Phase -> Refine shared phase.']
    lines+=['','## Individual boundary verification','','| Case | Quantity | Unit | Maximum absolute error | Final signed error |','|---|---|---|---|---|']
    for r in boundary_summary:lines.append(f"| {r['case']} | {r['metric']} | {r['unit']} | {r['maximum_absolute_error']:.8g} | {r['final_signed_error']:+.8g} |")
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print('\n'.join(lines[:9]),flush=True)

if __name__=='__main__':main()
