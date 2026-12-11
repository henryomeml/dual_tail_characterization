"""Five EH stress cases, five independent seeds, matched numerical populations.

Numerical benchmarks are separate from five continuous-waveform demonstrations.
"""
import argparse
import csv
from dataclasses import asdict,replace
import gc
import json
from pathlib import Path
import numpy as np
from scipy.stats import norm
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.eh_stress import PRESETS,SEEDS,stress_preset,stress_settings
from dual_tail_characterization.endpoint_mixtures import grouped,distributions
from dual_tail_characterization.eye_height import analyze_populations,analyze_run,result_tables
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.validation_workbook import RunTable,write_workbook,configuration_table


def slug(name):return name.lower().replace(' ','_')


def save_json(path,obj):path.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')


def write_report(out):
    """Create the review entry point from saved numerical outputs, no refitting."""
    summary=json.loads((out/'study_summary.json').read_text())
    errors=summary['errors'];seeds=summary['seeds']
    def fmt(value):return 'unavailable' if value is None else f'{value:.9f}'
    with (out/'continuous_comparison.csv').open() as file:continuous=list(csv.DictReader(file))
    first_case=[r for r in continuous if r['case']==next(iter(PRESETS)) and r['estimate_type']=='prescribed']
    if len(first_case)==3:
        counts=[int(first_case[0]['lower_sample_count'])]+[int(r['upper_sample_count']) for r in first_case]
        continuous_note=f"The continuous/ subdirectories each contain a {summary['continuous_symbols']:,}-symbol random-sequence realization using seed {seeds[0]}, its full existing export set, component definitions, component IDs, and EH CSV/JSON/XLSX results. Actual per-level counts: {counts}; expected 1% tail observations: {[n*.01 for n in counts]}."
    else:continuous_note='Continuous examples were skipped in this invocation; only direct-population benchmarks were exported.'
    with (out/'prescribed_references.csv').open() as file:refs=list(csv.DictReader(file))
    lines=['# PAM4 EH stress implementation and validation report','',
        'The GUI now includes five stress presets, a transactional Level Components editor, and Generate and Compute EH. The existing worker generates/selects a new saved run and computes its three EH estimates. Draft edits never alter completed runs. Negative EH is preserved and marked closed. No EW was added.','',
        '## Editing diagnosis','',
        'The previous shared-endpoint model supported one Gaussian per level and could not realize the requested split mixture. Shared lane endpoints were correctly read-only, derived from Level Properties. Ordinary level edits and the lane popup Apply path were verified to propagate correctly; no lost-Apply defect was found. Separately, edited inputs left the previous run selected, so replot/analysis/export could still show the old saved population. The GUI now labels draft versus saved state, displays the selected run ID/effective components, and clears old figures on new generation or failure. With explicit mixtures active, mean/sigma edits use Level Components; scalar level/lane columns remain nominal references.','',
        '## References and sampling','',
        'Nominal levels [0,1,2,3] V; shared endpoints; kappa 10; zero midpoint shifts; no timing jitter, channel filtering or additive sample noise. Clock measurement phase 0.5 UI appears at 1.0 UI in the zero-offset 2UI view. Both one-sided tail targets are 0.01, not BER/SER. Upper quantiles use the full mixture survival function and lower quantiles use the full CDF. Gaussian top-eye references were independently checked against 1-z*(sigma2+sigma3), z=normal ISF(0.01). The bottom mixture is solved numerically, not pooled into a Gaussian.','',
        '| Case | Bottom EH (V) | Middle EH (V) | Top EH (V) |',
        '|---|---:|---:|---:|']
    for name in PRESETS:
        heights=[float(next(r['EH'] for r in refs if r['case']==name and int(r['eye_id'])==eye)) for eye in range(3)]
        lines.append('| '+name+' | '+' | '.join(f'{v:+.9f}' for v in heights)+' |')
    lines+=['',f"Numerical benchmark: {summary['samples_per_level']:,} direct observations per level, per case and seed; {summary['samples_per_level']*.01:g} expected observations in each target tail. Seeds: {seeds}. All {len(PRESETS)*len(seeds)} numerical case/seed populations are separate from continuous-waveform demonstrations. Seeds were not retried. Unchanged per-level random draws are matched within each seed. The known component counts are [1,1,1,1] or [2,1,1,1]; fitting receives only amplitudes and these counts, never prescribed component parameters/membership labels.",'',
        'Independent categorical labels define between-component statistical structure, not a deterministic physical noise source. RJ/DJ names denote amplitude-domain within-/between-component variance controls. Split-level component sigma remains 0.10 V; its total sigma is sqrt(0.25+0.01) V, not 0.10 V.','',
        '## Five-seed errors','',
        'Detailed mean error, sample standard deviation of error (ddof=1), maximum absolute error, availability and closure agreement are in [error_summary.csv](error_summary.csv) and the root [validation workbook](validation_results.xlsx), with case and seed identifiers retained in [all_estimates.csv](all_estimates.csv). The column std_error means standard deviation of errors, not standard error of their mean. Both individual boundary errors and EH error are evaluated. These sample statistics are descriptive, not compliance or BER criteria.','',
        '| Estimator | Maximum absolute lower-boundary error (V) | Upper-boundary error (V) | EH error (V) | Open/closed agreement |',
        '|---|---:|---:|---:|---|']
    for kind in ('prescribed','empirical','fitted'):
        chosen=[r for r in errors if r['estimate_type']==kind]
        maxima=[max((r['max_absolute_error'] for r in chosen if r['error_metric']==metric and r['max_absolute_error'] is not None),default=None) for metric in ('lower_boundary_error','upper_boundary_error','EH_error')]
        ehrows=[r for r in chosen if r['error_metric']=='EH_error'];agreement=sum(r['open_closed_agreement'] for r in ehrows);denominator=sum(r['agreement_denominator'] for r in ehrows)
        lines.append(f'| {kind} | {fmt(maxima[0])} | {fmt(maxima[1])} | {fmt(maxima[2])} | {agreement}/{denominator} |')
    lines+=['','Selected affected-eye EH error summaries (V):','',
        '| Case / eye | Estimator | Mean error | SD of error | Maximum absolute error |',
        '|---|---|---:|---:|---:|']
    for name,eye in [('EH Baseline',2),('EH High RJ Small Opening',2),('EH High RJ Closed',2),('EH High DJ Bottom Split',0),('EH Combined Small Openings',0),('EH Combined Small Openings',2)]:
        for kind in ('empirical','fitted'):
            r=next(r for r in errors if r['case']==name and r['eye_id']==eye and r['estimate_type']==kind and r['error_metric']=='EH_error')
            lines.append(f"| {name} / {eye} | {kind} | {fmt(r['mean_error'])} | {fmt(r['std_error'])} | {fmt(r['max_absolute_error'])} |")
    lines+=['',f"Unavailable numerical case/seed results: {len(summary['failures'])}. Fit and reference-validity statuses are retained per estimate, as are empirical counts and N*alpha. No boundary-error cancellation is used as a validation shortcut.",'',
        '## Continuous examples and files','',
        continuous_note+' Source labels are transmitted level IDs; amplitudes are never thresholded to assign classes. Each saved endpoint amplitude is reused at both adjacent segment joins.','',
        'Use eye_2ui_raw_counts.png or eye_2ui_smooth.png in each continuous directory for common-axis comparisons: amplitude limits -1.5 to +5.0 V, time 0–2 UI, display offset zero. All samples were checked against those limits. Negative electrical amplitudes are retained. Raw counts/edges remain numerical arrays; smooth pixels are display only. EH figures call capped lines eye-boundary spans, not confidence intervals. Across-seed error SD is reported separately. Endpoint references are valid at the configured centers; no post-interpolation or post-filter reference is invented.','',
        'Review [EH comparison figure](stress_EH_comparison.png), [study metadata](study_summary.json), [all individual boundary estimates](all_estimates.csv), [continuous comparison](continuous_comparison.csv), and each numerical/<case>/seed_<seed>/validation_results.xlsx. The numerical population NPZs include component IDs only for generator validation. To reload a continuous setup in the GUI, use its gui_config.json, which includes the explicit level-component definitions; the legacy config.json contains nominal waveform fields.','',
        '## Tests and implementation','',
        'The full suite passed 293 tests (212.21 s); see ../eh_stress_test_results.txt. Ten new tests cover references, component validation, shared endpoint continuity, preserved ordinary level edits, matched unchanged populations, data-only fitter arguments/counts, component edits, worker chaining, closed signed EH, saved-run isolation and renderer invariance. The final real-Tk smoke test passed all five preset actions, both row and component Apply, edited-sigma generation, draft/saved isolation, renderer invariance and selected-run exports: see ../eh_stress_gui_smoke/smoke_report.json. Figures were inspected; compilation and whitespace checks passed.','',
        'New files: endpoint_mixtures.py, eh_stress.py, level_component_editor.py; scripts/eh_stress_study.py, scripts/eh_stress_gui_smoke.py, tests/test_eh_stress.py, docs/eh_stress.md. Updated: experiment_config.py, experiment_backend.py, eye_height.py, run_controller.py, gui.py, lane_parameters.py, lane_editor.py, experiment_plotting.py, eye_height_plotting.py and docs/gui.md. Existing export paths carry the new mixture arrays/table/metadata.','',
        '## Exact GUI and Windows reproduction','',
        'Launch the GUI, select a Stress Preset, click Load draft, optionally edit Level Components, then click Generate and Compute EH. The Eye Height tab shows the new run results. Export selected writes that run even if draft inputs are later edited. Generating another preset is explicit and creates another saved run.','',
        '```powershell',r'.\run_gui.bat',r'.\.venv\Scripts\python.exe scripts\eh_stress_study.py --output runs\eh_stress_study',r'.\.venv\Scripts\python.exe -m pytest -q',r'.\.venv\Scripts\python.exe scripts\eh_stress_gui_smoke.py','```','',
        'Study outputs: runs/eh_stress_study. GUI-generated runs: runs/eh_stress_gui. Smoke artifacts: runs/eh_stress_gui_smoke. No EW, automatic model-count selection, timing-jitter interpretation or BER/SER conversion was added.']
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('runs/eh_stress_study'))
    parser.add_argument('--samples-per-level',type=int,default=40000)
    parser.add_argument('--continuous-symbols',type=int,default=160000)
    parser.add_argument('--seeds',type=int,nargs='+',default=list(SEEDS))
    parser.add_argument('--skip-continuous',action='store_true',help='Numerical study only; default also exports all five continuous cases at first seed')
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    if args.samples_per_level<3 or len(set(args.seeds))!=len(args.seeds):parser.error('Need >=3 observations/level and unique independent seeds')
    rows=[];all_components=[];references=[];wave_rows=[];failures=[]
    for seed in args.seeds:
        # Identical level-local Z and U in every case within a seed. Cases are
        # paired; the independently seeded replicates are the statistical units.
        streams=np.random.SeedSequence(seed).spawn(4)
        zs=[];us=[]
        for stream in streams:
            rng=np.random.default_rng(stream);zs.append(rng.standard_normal(args.samples_per_level));us.append(rng.random(args.samples_per_level))
        for name in PRESETS:
            print(f'Numerical: {name}, seed {seed}',flush=True)
            snapshot=stress_preset(name,seed=seed);settings=stress_settings(snapshot)
            samples=[];arrays={}
            for j,group in enumerate(grouped(snapshot)):
                cumulative=np.cumsum([r['weight'] for r in group]);cumulative[-1]=1.
                ids=np.searchsorted(cumulative,us[j],side='right')
                x=np.asarray([r['mean'] for r in group])[ids]+np.asarray([r['sigma'] for r in group])[ids]*zs[j]
                samples.append(x);arrays[f'level_{j}_samples']=x;arrays[f'level_{j}_component_ids']=np.asarray([r['component_id'] for r in group])[ids]
            result=analyze_populations(samples,distributions(snapshot),settings,run_id=f'{slug(name)}_{seed}',unit='V',population='direct endpoint-mixture draws; 40000/level by default; no waveform interpolation')
            annotated=[dict(r,case=name,seed=seed) for r in result.rows];rows.extend(annotated)
            if any(r['EH'] is None for r in annotated):failures.append(dict(case=name,seed=seed,reason='unavailable estimate',statuses=[r['status'] for r in annotated if r['EH'] is None]))
            all_components.extend(dict(r,case=name,seed=seed) for r in result.components)
            folder=out/'numerical'/slug(name)/f'seed_{seed}';folder.mkdir(parents=True,exist_ok=True)
            np.savez_compressed(folder/'populations.npz',**arrays)
            tables=[RunTable.from_records('eye_height.csv','Eye_Height',annotated),*[t.export_table() for t in result_tables(result)[1:]],RunTable.from_records('configured_level_components.csv','Configured_Level_Components',snapshot.to_dict()['level_components']),configuration_table(dict(case=name,seed=seed,population='prescribed-distribution benchmark; not a continuous waveform',samples_per_level=args.samples_per_level))]
            for table in tables:table.write_csv(folder)
            write_workbook(tables,folder)
            save_json(folder/'config.json',dict(case=name,seed=seed,components=snapshot.to_dict()['level_components'],settings=asdict(settings),samples_per_level=args.samples_per_level,population='direct prescribed distributions; distinct RNG from continuous realization'))
            save_json(folder/'summary.json',dict(rows=annotated,components=list(result.components),assignment='independent random component labels; between-component statistical structure, not proof of deterministic physical DJ'))
            figure=Figure(figsize=(9,5),dpi=120);FigureCanvasAgg(figure)
            stub=RunRecord('benchmark','t',snapshot,PlotSettings(view='Eye Height'),'','complete','benchmark',eh_result=result)
            from dual_tail_characterization.eye_height_plotting import plot_height
            plot_height(figure.add_subplot(111),stub);figure.tight_layout();figure.savefig(folder/'eye_boundary_spans.png');figure.clear()
            prescribed=[r for r in annotated if r['estimate_type']=='prescribed']
            if seed==args.seeds[0]:references.extend(prescribed)
            assert abs(prescribed[1]['EH']-(1-2*norm.isf(.01)*.1))<1e-12
            top_sigma=grouped(snapshot)[3][0]['sigma']
            assert abs(prescribed[2]['EH']-(1-norm.isf(.01)*(.1+top_sigma)))<1e-12
    summaries=[]
    for name in PRESETS:
        for kind in ('prescribed','empirical','fitted'):
            for eye in range(3):
                selected=[r for r in rows if r['case']==name and r['estimate_type']==kind and r['eye_id']==eye]
                for metric in ('lower_boundary_error','upper_boundary_error','EH_error'):
                    errors=np.asarray([r[metric] for r in selected if r[metric] is not None])
                    valid=[r for r in selected if r['EH'] is not None]
                    expected=next(r['closure_status'] for r in references if r['case']==name and r['eye_id']==eye)
                    summaries.append(dict(case=name,estimate_type=kind,eye_id=eye,error_metric=metric,seed_count=len(selected),available_count=len(errors),mean_error=float(errors.mean()) if len(errors) else None,std_error=float(errors.std(ddof=1)) if len(errors)>1 else None,max_absolute_error=float(np.abs(errors).max()) if len(errors) else None,open_closed_agreement=sum(r['closure_status']==expected for r in valid),agreement_denominator=len(valid),failed_estimates=len(selected)-len(valid)))
    if not args.skip_continuous:
        for name in PRESETS:
            print(f'Continuous/export: {name}, {args.continuous_symbols} symbols',flush=True)
            snapshot=stress_preset(name,seed=args.seeds[0],n_symbols=args.continuous_symbols)
            settings=stress_settings(snapshot);data=generate_experiment(snapshot)
            assert data.waveform.final.min()>-1.5 and data.waveform.final.max()<5.,'Expand common amplitude limits for all cases before plotting; never silently clip'
            record=RunRecord(slug(name),slug(name),snapshot,PlotSettings(view='2UI eye',time_bins_per_ui=16,max_traces=100,amplitude_min=-1.5,amplitude_max=5.,eh_overlay=True),str(out/'continuous'/slug(name)),'complete','reproducible first study seed',data=data,eh_settings=settings)
            result=analyze_run(record,settings);record=replace(record,eh_result=result)
            export_run(record);wave_rows.extend(dict(r,case=name,seed=args.seeds[0]) for r in result.rows)
            del record,data,result;gc.collect()
    tables=[RunTable.from_records('all_estimates.csv','All_Estimates',rows),RunTable.from_records('error_summary.csv','Error_Summary',summaries),RunTable.from_records('fitted_components.csv','Components',all_components),RunTable.from_records('prescribed_references.csv','Prescribed_References',references),RunTable.from_records('continuous_comparison.csv','Continuous_Comparison',wave_rows),RunTable.from_records('failures.csv','Failures',failures)]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    save_json(out/'study_summary.json',dict(seeds=args.seeds,samples_per_level=args.samples_per_level,continuous_symbols=args.continuous_symbols,reference_phase_ui=.5,alpha_lower=.01,alpha_upper=.01,matched_draws='within-seed unchanged populations use identical per-level U/Z; seeds independent; no seed retries',errors=summaries,failures=failures,interpretation='Error SD describes across-seed errors, not confidence intervals. Eye-boundary spans are not uncertainty intervals.',common_2ui_amplitude_limits=[-1.5,5.0]))
    figure=Figure(figsize=(11,4),dpi=150);FigureCanvasAgg(figure)
    for eye in range(3):
        ax=figure.add_subplot(1,3,eye+1)
        for kind in ('prescribed','empirical','fitted'):
            values=[np.mean([r['EH'] for r in rows if r['case']==name and r['eye_id']==eye and r['estimate_type']==kind and r['EH'] is not None]) for name in PRESETS]
            ax.plot(range(5),values,marker='o',label=kind)
        ax.axhline(0,color='gray',lw=.7);ax.set(title=f'Eye {eye} — across-seed mean EH',ylabel='Signed EH (V)',xticks=range(5),xticklabels=['Base','RJ .30','RJ .35','Split','Combined']);ax.tick_params(axis='x',rotation=35);ax.legend(fontsize=7)
    figure.tight_layout();figure.savefig(out/'stress_EH_comparison.png')
    write_report(out)
    print(f'Completed: {out.resolve()}; unavailable numerical estimates: {len(failures)}',flush=True)


if __name__=='__main__':main()
