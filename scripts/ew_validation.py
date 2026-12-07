"""Five-seed direct timing references plus saved-waveform EW demonstrations."""
import argparse,csv,json
from dataclasses import asdict,replace
from pathlib import Path
import numpy as np
from scipy.stats import norm
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.eye_width import EWSettings,analyze_crossing_populations,analyze_width,width_tables,eh_signature
from dual_tail_characterization.eye_height import analyze_run
from dual_tail_characterization.level_analysis import Components
from dual_tail_characterization.eh_stress import SEEDS,stress_preset,stress_settings
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def save(path,data):path.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')


def write_report(out):
    summary=json.loads((out/'summary.json').read_text())
    with (out/'all_estimates.csv').open() as file:rows=list(csv.DictReader(file))
    with (out/'waveform_comparison.csv').open() as file:waveforms=list(csv.DictReader(file))
    lines=['# Fixed-amplitude EW implementation and validation report','',
        'Implemented saved-sample crossing extraction, fixed-amplitude dual-tail EW, the Eye Width GUI tab, worker/run-state and EH dependency handling, 2UI overlays, diagnostic histogram/CDF plots, and existing CSV/JSON/Excel export integration. EH and rendering remain separate. No center iteration, multislice refinement, automatic K, BER/SER conversion, or timing-jitter generation was added.','',
        '## Definitions and safeguards','',
        'The default amplitude is the midpoint of explicitly chosen fitted EH boundaries at the saved EH phase. Manual amplitude is supported. No other EH estimate is silently substituted. EH-closed cases require explicit diagnostic permission, and timing-open results do not make them amplitude-open. Reference phase defaults to nominal center 1 UI on the zero-offset 2UI source clock, independent of display offset.','',
        'One saved-sample crossing is accepted per eligible center-to-center source segment. Eligibility uses transmitted symbol labels straddling the nominal eye. Multiple crossings and plateaus are ambiguous; no crossings are missing. Half-open source segments own their start and exclude their end to avoid double-counting. Actual observed rising/falling and transition-class weights are retained. Event ledgers preserve source segment/central-symbol IDs, absolute source times, unwrapped common-axis times and exclusion reasons. Sides need not be paired.','',
        'Primary estimates are conditional on eligible events with accepted unique crossings. Default minimum accepted count is 20/side, maximum excluded fraction is 0.01 and weak tail support is N*alpha<10. Material exclusions retain conditional estimates but flag them not fully validated; unavailable estimates remain null.','',
        'ell uses the late left tail, r the early right tail. Signed full EW=r-ell, midpoint=(ell+r)/2, margins=t_ref-ell and r-t_ref. Common symmetric width=2*max(0,min(margins)), equivalently max(0,EW_full-2*abs(midpoint-t_ref)). Signed margins/full EW are retained. Midpoint is not an optimized center. All time results are in UI, seconds and ps.','',
        'Timing EM fits reuse the data-only 1D fitter in UI, with explicit left/right K and floor 1e-10 UI², not a V² or seconds² floor. Full-mixture upper quantiles use direct SF. Point masses within the recorded 1e-10 UI tolerance remain empirical; fitted values are unavailable rather than receiving artificial finite sigma. K=1 convergence is not a Gaussian validation; histograms/CDFs remain visible.','',
        '## Five-seed direct distribution study','',
        f"Seeds {summary['seeds']}; {summary['samples_per_side']:,} observations per side and seed. Direct timing distributions are separate from waveform simulation. Gaussian means are -0.5/+0.5 UI relative to reference, sigmas 0.02 UI. The 1%/1% reference full EW is {summary['benchmark_reference_UI']:.12f} UI, or {100*summary['benchmark_reference_UI']:.9f} ps at 100 ps/UI. Unequal targets/sigmas, a mixed-left fixture, and a negative-width fixture are also independently checked. Mixture residual checks use SciPy normal CDF/SF sums independent of the production inverter.",'',
        '| Case | Left boundary (UI) | Right boundary (UI) | Signed EW (UI) | Timing status |',
        '|---|---:|---:|---:|---|']
    for case in ('gaussian','unequal','mixed_left','closed'):
        row=next(r for r in rows if r['case']==case and r['estimate_type']=='prescribed')
        lines.append(f"| {case} | {float(row['ell_ui']):.9f} | {float(row['r_ui']):.9f} | {float(row['EW_full_ui']):+.9f} | {row['timing_closure_status']} |")
    lines+=['','Errors are estimated minus prescribed. SD is sample SD across five independent seeds (ddof=1), not a confidence interval. No seeds were retried.','',
        '| Case | Estimator | Metric (UI) | Mean error | SD error | Maximum absolute error | Open/closed agreement |',
        '|---|---|---|---:|---:|---:|---|']
    for row in summary['errors']:
        if row['estimate_type']=='prescribed':continue
        def fmt(x):return 'unavailable' if x is None else f'{x:.9g}'
        lines.append(f"| {row['case']} | {row['estimate_type']} | {row['error_metric']} | {fmt(row['mean_error'])} | {fmt(row['SD_error'])} | {fmt(row['max_absolute_error'])} | {row['open_closed_agreement']}/{row['agreement_denominator']} |")
    lines+=['',f"Unavailable direct estimates: {len(summary['failures'])}. See [error summary](error_summary.csv), [all direct estimates](all_estimates.csv), and [summary workbook](validation_results.xlsx). Each direct case/seed has its own workbook, settings and raw populations NPZ. Direct populations have no physical source segments; waveform crossing ledgers are exported separately.",'',
        '## Waveform integration and interpolation','',
        'Waveform examples are clean PAM4, the existing impaired endpoint-mixture model, and filtered/sample-noisy PAM4. Each retains its actual distribution. No waveform fit or empirical quantile is presented as prescribed timing truth. Every waveform export includes all EH outputs plus EW_Settings, EW_Crossings, EW_Event_Status, EW_Components, Eye_Width and EW_Validation sheets/CSV equivalents. The validation sheet is empty when an independent timing reference is unavailable; result rows explain why.','',
        '| Waveform | Eye | Left accepted / eligible | Right accepted / eligible | Empirical EW (UI) | Quality | EH closure |',
        '|---|---:|---|---|---:|---|---|']
    for row in waveforms:
        if row['estimate_type']!='empirical':continue
        width=f"{float(row['EW_full_ui']):.9f}" if row['EW_full_ui'] else 'unavailable'
        lines.append(f"| {row['case']} | {row['eye_id']} | {row['left_accepted']}/{row['left_eligible']} | {row['right_accepted']}/{row['right_eligible']} | {width} | {row['population_quality']} | {row['EH_closure_status']} |")
    lines+=['','[Interpolation validation](interpolation_validation.csv) independently solves the warped normalized logistic for rising and falling connectors at amplitude 0.37 with midpoint shifts +0.07 and -0.04 UI. Increasing saved samples/UI reduces linear-crossing interpolation error; no analytic reconstruction is used by measurement.','',
        '| Samples/UI | Direction | Maximum interpolation error (UI) |','|---:|---|---:|']
    for row in summary['interpolation']:lines.append(f"| {row['samples_per_ui']} | {row['direction']} | {row['max_interpolation_error_ui']:.9g} |")
    lines+=['','## Review outputs and reproduce','',
        'Inspect direct/gaussian/seed_123/histogram_cdf.png and direct/mixed_left/seed_123/histogram_cdf.png for model comparisons, and waveforms/<case>/ew_eye_<id>_diagnostics.png plus eye_2ui_raw_counts.png / eye_2ui_smooth.png. Tables include individual boundaries, signed full width/margins, symmetric common width, fixed-reference skew, actual counts, tail support, exclusion rates, convergence, floor units and reference validity. All raw crossings come from saved samples, never rendered coverage.','',
        'The GUI worker uses selected-run snapshots. EW edits invalidate EW; EH edits or recomputation invalidate dependent EW. An EH signature rejects stale worker results. Display changes only redraw cached analysis. Export does not silently calculate EW and does not turn unavailable values into zero. Independent finite lanes are unsupported because there is no preceding/following continuous-symbol history.','',
        'Tests/logs: ../ew_full_test_results.txt and ../ew_final_target_test_results.txt. GUI smoke report: ../ew_gui_smoke/smoke_report.json. New tests cover analytic tails and mixtures, residuals, negative widths/margins, common-width identity, missing/multiple/plateau crossings, endpoint ownership, no eligible events, constant/point-mass waveforms, midpoint shifts and interpolation convergence, UI/seconds, render invariance, EH stale dependencies and workbook consistency. An initial overlapping rerun collided in the shared pytest temporary folder; final verification uses isolated folders. Figures were inspected; see completion notes for final counts.','',
        'Changed implementation: eye_width.py, eye_width_gui.py, eye_width_plotting.py (new); run_controller.py, gui.py, eye_height_gui.py, experiment_plotting.py, experiment_export.py, experiment_backend.py. Validation: tests/test_eye_width.py, scripts/ew_validation.py, scripts/ew_gui_smoke.py; existing renderer availability assertion updated. Documentation: docs/eye_width.md and docs/gui.md.','',
        '```powershell',r'.\run_gui.bat',r'.\.venv\Scripts\python.exe scripts\ew_validation.py --output runs\ew_validation',r'.\.venv\Scripts\python.exe -m pytest -q',r'.\.venv\Scripts\python.exe scripts\ew_gui_smoke.py','```','',
        'GUI: generate/select a run; Compute EH; open Eye Width; choose eye, explicit EH midpoint or manual amplitude, reference, tails and K; click Compute EW for selected saved run. Show crossing histograms/CDFs or enable the 2UI overlay. Export selected preserves that run even if generator draft inputs have changed.']
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('runs/ew_validation'))
    parser.add_argument('--samples-per-side',type=int,default=40000)
    parser.add_argument('--waveform-symbols',type=int,default=4096)
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    allrows=[];allparams=[];failures=[];summaries=[];wave_rows=[]
    definitions={
        'gaussian':((Components([1],[.5],[.02]),Components([1],[1.5],[.02])),EWSettings()),
        'unequal':((Components([1],[.5],[.015]),Components([1],[1.5],[.04])),EWSettings(alpha_left=.023,alpha_right=.007)),
        'mixed_left':((Components([.7,.3],[.45,.60],[.02,.035]),Components([1],[1.5],[.025])),EWSettings(left_components=2)),
        'closed':((Components([1],[.95],[.05]),Components([1],[1.05],[.05])),EWSettings()),
    }
    for case,(refs,settings) in definitions.items():
        for seed in SEEDS:
            print(f'Direct {case}, seed {seed}',flush=True)
            rng=np.random.default_rng(seed);populations=[];arrays={}
            for side,p in zip(('left','right'),refs):
                labels=rng.choice(len(p.weights),args.samples_per_side,p=p.weights)
                x=np.asarray(p.means)[labels]+np.asarray(p.sigmas)[labels]*rng.standard_normal(args.samples_per_side)
                populations.append(x);arrays[side+'_ui']=x;arrays[side+'_component_ids']=labels
            result=analyze_crossing_populations(*populations,settings,run_id=f'{case}_{seed}',eye_id=0,amplitude=None,period=100e-12,references=refs,reference_reason='independently prescribed timing populations, not a waveform simulator')
            rows=[dict(row,case=case,seed=seed) for row in result.rows];allrows.extend(rows);allparams.extend(dict(row,case=case,seed=seed) for row in result.components)
            for row in rows:
                if row['EW_full_ui'] is None:failures.append(dict(case=case,seed=seed,estimate_type=row['estimate_type'],status=row['status']))
            reference=rows[0]
            for side,key,alpha in ((0,'ell_ui',settings.alpha_left),(1,'r_ui',settings.alpha_right)):
                p=refs[side];fn=norm.sf if side==0 else norm.cdf
                probability=sum(w*fn(reference[key],mu,sd) for w,mu,sd in zip(p.weights,p.means,p.sigmas))
                assert abs(probability-alpha)<1e-11
            if case=='gaussian':assert abs(reference['EW_full_ui']-(1-2*.02*norm.isf(.01)))<1e-12
            if case=='unequal':assert abs(reference['ell_ui']-(.5+.015*norm.isf(.023)))<1e-12 and abs(reference['r_ui']-(1.5+.04*norm.ppf(.007)))<1e-12
            if case=='closed':assert reference['EW_full_ui']<0 and reference['timing_closure_status']=='closed'
            folder=out/'direct'/case/f'seed_{seed}';folder.mkdir(parents=True,exist_ok=True)
            np.savez_compressed(folder/'crossing_populations.npz',**arrays)
            tables=[t.export_table() for t in width_tables(result)]
            for table in tables:table.write_csv(folder)
            write_workbook(tables,folder)
            save(folder/'config.json',dict(population='direct timing-distribution benchmark; no physical waveform segments',case=case,seed=seed,settings=asdict(settings),references=[asdict(p) for p in refs],samples_per_side=args.samples_per_side))
            save(folder/'summary.json',dict(rows=rows,components=list(result.components),raw_populations='crossing_populations.npz; separate from waveform crossing ledgers'))
            if seed==SEEDS[0]:
                from dual_tail_characterization.eye_width_plotting import plot_width
                events=tuple(dict(eye_id=0,side=side,crossing_time_ui=float(x),acceptance_status='accepted') for side,population in zip(('left','right'),populations) for x in population)
                display=replace(result,crossings=events)
                stub=RunRecord(case,'t',clear_preset(),PlotSettings(),'','complete','benchmark',ew_result=display,ew_settings=settings)
                figure=Figure(figsize=(10,7),dpi=130);FigureCanvasAgg(figure);plot_width(figure,stub);figure.savefig(folder/'histogram_cdf.png');figure.clear()
    for case in definitions:
        reference=next(r for r in allrows if r['case']==case and r['estimate_type']=='prescribed')
        for kind in ('prescribed','empirical','fitted'):
            rows=[r for r in allrows if r['case']==case and r['estimate_type']==kind]
            for metric in ('ell_error_ui','r_error_ui','EW_full_error_ui'):
                errors=np.array([r[metric] for r in rows if r[metric] is not None]);available=[r for r in rows if r['EW_full_ui'] is not None]
                summaries.append(dict(case=case,estimate_type=kind,error_metric=metric,seed_count=len(rows),available_count=len(errors),mean_error=float(errors.mean()) if len(errors) else None,SD_error=float(errors.std(ddof=1)) if len(errors)>1 else None,max_absolute_error=float(np.abs(errors).max()) if len(errors) else None,open_closed_agreement=sum(r['timing_closure_status']==reference['timing_closure_status'] for r in available),agreement_denominator=len(available)))
    for case in ('clean_pam4','impaired_mixture','filtered_noisy'):
        print('Waveform '+case,flush=True)
        if case=='impaired_mixture':snapshot=stress_preset('EH Combined Small Openings',n_symbols=args.waveform_symbols,samples_per_ui=32)
        else:
            raw=clear_preset(mode='continuous_filter' if case=='filtered_noisy' else 'shared_endpoints').to_dict()
            raw['base'].update(n_symbols=args.waveform_symbols,samples_per_ui=32,amplitude_unit='V')
            for row in raw['levels']:row['sigma']=0.
            if case=='filtered_noisy':raw['base'].update(channel_bandwidth_hz=5e9,noise_std=.02)
            snapshot=ExperimentConfig.parse(raw)
        record=RunRecord(case,case,snapshot,PlotSettings(time_bins_per_ui=32,max_traces=100,ew_overlay=True),str(out/'waveforms'/case),'complete','seed 123',data=generate_experiment(snapshot))
        eh=analyze_run(record,stress_settings(snapshot));record=replace(record,eh_settings=eh.settings,eh_result=eh)
        settings=EWSettings(diagnostic_closed_eh=case=='filtered_noisy')
        result=analyze_width(record,settings);record=replace(record,ew_settings=settings,ew_result=result)
        export_run(record);wave_rows.extend(dict(row,case=case) for row in result.rows)
    # Reuse the independent analytic connector tests and record a numerical
    # convergence table without injecting timing jitter into waveforms.
    from scipy.optimize import brentq
    from dual_tail_characterization.lane_parameters import LaneDraft
    interpolation=[]
    for samples_per_ui in (16,32,64,128):
        raw=clear_preset(n=2).to_dict();raw['base'].update(samples_per_ui=samples_per_ui,n_symbols=64,symbol_mode='explicit',sequence=[k%2 for k in range(64)])
        for row in raw['levels']:row['sigma']=0.
        draft=LaneDraft(ExperimentConfig.parse(raw))
        for row in draft.rows:row['phase_shift']=.07 if row['start']==0 else -.04
        snapshot=draft.apply();record=RunRecord('deterministic','t',snapshot,PlotSettings(time_bins_per_ui=16,lane_end=1),'','complete','test',data=generate_experiment(snapshot))
        ew=analyze_width(record,EWSettings(amplitude_source='manual',manual_amplitude=.37,min_accepted=2))
        for direction,a,b,center in (('rising',0,1,.57),('falling',1,0,.46)):
            def analytic(u):
                q=u*(1-center)/(center*(1-u)+u*(1-center))
                return a+(b-a)*.5*(1+np.tanh(5*(q-.5))/np.tanh(2.5))
            exact=brentq(lambda u:analytic(u)-.37,0,1)
            errors=[abs(row['source_crossing_ui']-row['source_segment_start_ui']-exact) for row in ew.crossings if row['direction']==direction]
            interpolation.append(dict(samples_per_ui=samples_per_ui,direction=direction,midpoint_shift_ui=center-.5,amplitude_section=.37,analytic_segment_phase_ui=exact,max_interpolation_error_ui=max(errors)))
    tables=[RunTable.from_records('all_estimates.csv','Eye_Width',allrows),RunTable.from_records('error_summary.csv','EW_Validation',summaries),RunTable.from_records('components.csv','EW_Components',allparams),RunTable.from_records('waveform_comparison.csv','Waveform_Comparison',wave_rows),RunTable.from_records('interpolation_validation.csv','Interpolation_Validation',interpolation)]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    save(out/'summary.json',dict(seeds=list(SEEDS),samples_per_side=args.samples_per_side,failures=failures,errors=summaries,interpolation=interpolation,prescribed_scope='direct distributions only; waveform timing reference unavailable',benchmark_reference_UI=1-2*.02*norm.isf(.01),limitations='fixed amplitude/reference only; no center iteration, multislice, automatic K, or BER/SER; direct NPZs have no source waveform segment IDs'))
    write_report(out)
    print('EW validation complete: '+str(out.resolve()),flush=True)


if __name__=='__main__':main()
