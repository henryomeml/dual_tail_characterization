"""Controlled bottom-eye waveform stress; class-aware model stays experimental."""
import argparse,csv,gc,json,time
from pathlib import Path
from dataclasses import replace,asdict
from types import SimpleNamespace
import numpy as np
from scipy.special import ndtr
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.experiment_config import ExperimentConfig
from dual_tail_characterization.waveform import generate_waveform
from dual_tail_characterization.experiment_backend import RunData
from dual_tail_characterization.eye_width import EWSettings,EWResult,analyze_width,crossing_classes,analyze_crossing_populations
from dual_tail_characterization.ew_analytical import analytical_reference
from dual_tail_characterization.ew_timing_stress import stress_assignments,generate_stressed_waveform,reference_components,fit_class_aware,quantile,probability
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def save(path,value):path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')

def record(snapshot,w):return SimpleNamespace(run_id='stress',snapshot=snapshot,data=RunData(snapshot.mode,w,{},(),''),eh_result=None)

def boundaries(components):
    return [quantile([c for c in components if c['edge']==edge],p) for edge,p in [('left',.99),('right',.01)]]


def plot(folder,result,reference,aware,seed,filename='edge_probabilities.png',data_source='Interpolated'):
    fig=Figure(figsize=(13,8),dpi=150);FigureCanvasAgg(fig)
    empirical=next(r for r in result.rows if r['estimate_type']=='empirical');pooled=next(r for r in result.rows if r['estimate_type']=='fitted')
    for col,edge in enumerate(('left','right')):
        x=np.sort([e['crossing_time_ui'] for e in result.crossings if e['side']==edge and e['acceptance_status']=='accepted'])
        ref=[c for c in reference if c['edge']==edge];fit=[c for c in aware if c['edge']==edge]
        grid=np.unique(np.r_[np.linspace(min(x.min(),min(c['low_ui'] for c in ref))-.12,max(x.max(),max(c['high_ui'] for c in ref))+.12,4000),[c[k] for c in ref+fit for k in ['low_ui','high_ui']]])
        full=fig.add_subplot(2,2,col+1);zoom=fig.add_subplot(2,2,col+3,sharex=full)
        empirical_p=np.arange(1,len(x)+1)/len(x)
        pooled_p=sum(c['weight']*ndtr((grid-c['mean_ui'])/c['sigma_ui']) for c in result.components if c['estimate_type']=='fitted' and c['side']==edge)
        # Explicit vertical jumps for point masses; continuous uniforms remain linear.
        tx=np.repeat(grid,2);reference_p=np.column_stack([probability(ref,grid,before=True),probability(ref,grid)]).ravel()
        aware_p=np.column_stack([probability(fit,grid,before=True),probability(fit,grid)]).ravel()
        for ax in (full,zoom):
            sf=lambda p:1-p if edge=='left' else p
            ax.plot(tx,sf(reference_p),color='black',lw=2,label='Configured reference / observed weights')
            ax.step(np.r_[grid[0],x,grid[-1]],sf(np.r_[0,empirical_p,1]),where='post',color='tab:blue',lw=1,label='Empirical (default)')
            ax.plot(grid,sf(pooled_p),color='tab:orange',label='Existing pooled Gaussian K=1')
            ax.plot(tx,sf(aware_p),color='tab:green',ls='--',label='Experimental class-aware point/uniform')
            ax.axhline(.01,color='gray',ls=':',label='1% target');ax.grid(alpha=.2)
        full.set(title=edge.title()+(' survival' if edge=='left' else ' CDF'),ylabel='Probability',ylim=(-.02,1.02));full.legend(fontsize=7)
        zoom.set(ylim=(0,.035),ylabel='Tail probability',xlabel='Existing common clock coordinate (UI)')
        key='ell_ui' if edge=='left' else 'r_ui';index=0 if edge=='left' else 1
        for name,t,color in [('reference',boundaries(reference)[index],'black'),('empirical',empirical[key],'tab:blue'),('pooled',pooled[key],'tab:orange'),('class-aware',boundaries(aware)[index],'tab:green')]:
            for ax in (full,zoom):ax.axvline(t,color=color,ls=':',label=f'{name}: {t:.6f} UI')
        zoom.legend(fontsize=7)
    law='Beta(2,2)' if any(c['kind']=='beta22' for c in reference) else 'uniform'
    fig.suptitle(f'{data_source} crossings: {law} bottom-eye stress, seed {seed}; 128 samples/UI',fontsize=11);fig.tight_layout(rect=(0,0,1,.94));fig.savefig(folder/filename);fig.clear()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',default='runs/ew_validation/waveforms/clean_pam4');parser.add_argument('--output',default=None);parser.add_argument('--law',choices=['uniform','beta22'],default='uniform');parser.add_argument('--uniform-benchmark',default='runs/ew_waveform_stress');parser.add_argument('--symbols',type=int,default=107000);parser.add_argument('--seeds',type=int,nargs='+',default=list(range(10)));args=parser.parse_args()
    started=time.monotonic();source=Path(args.source);out=Path(args.output or ('runs/ew_waveform_stress_beta22' if args.law=='beta22' else 'runs/ew_waveform_stress'));out.mkdir(parents=True,exist_ok=True)
    if args.law=='beta22' and out.resolve()==Path(args.uniform_benchmark).resolve():raise ValueError('Beta outputs must be separate from the uniform benchmark')
    raw=json.loads((source/'eye_width_analysis.json').read_text());snapshot=ExperimentConfig.parse(json.loads((source/'gui_config.json').read_text()))
    saved=EWResult(EWSettings(**raw['settings']),tuple(raw['rows']),tuple(raw['crossings']),tuple(raw['event_status']),tuple(raw['components']))
    clean_reference=analytical_reference(snapshot,saved);assignments,selection=stress_assignments(clean_reference)
    clean_emp=next(r for r in saved.rows if r['eye_id']==0 and r['estimate_type']=='empirical');amplitude=clean_emp['amplitude_section']
    settings=replace(saved.settings,eye_id=0,amplitude_source='manual',manual_amplitude=amplitude)
    assert settings.left_components==settings.right_components==1
    save(out/'stress_config.json',dict(source=str(source.resolve()),symbols=args.symbols,seeds=args.seeds,samples_per_ui=128,timing_law=args.law,amplitude_section=amplitude,reference_phase_ui=settings.reference_phase_ui,settings=asdict(settings),assignments=selection,
         physical_event_policy='one perturbation per source segment, reused on both edge projections; selected ordered pairs are stressed on both edges',waveform_warp='piecewise affine: (0,0), (nominal+delta,nominal), (1,1)',uniform_fit='class sample min/max MLE, no prescribed support supplied; deterministic class sample-median atom, no variance floor'))
    # Exact saved clean waveform and boundary rerun at the original sample rate.
    print('Zero-stress saved-clean rerun',flush=True)
    zero,draws=generate_stressed_waveform(snapshot,amplitude,assignments,123,scale=0,law=args.law)
    with np.load(source/'waveform.npz') as archive:assert np.array_equal(zero.final,archive['final'])
    zero_reference=[]
    zero_result=analyze_width(record(snapshot,zero),settings,before_fit=lambda eye,a,events,counts:zero_reference.extend(reference_components(snapshot,events,a,assignments,scale=0,law=args.law)))
    for kind in ('empirical','fitted'):
        expected=next(r for r in saved.rows if r['eye_id']==0 and r['estimate_type']==kind);actual=next(r for r in zero_result.rows if r['estimate_type']==kind)
        for key in ('ell_ui','r_ui','EW_full_ui'):assert abs(actual[key]-expected[key])<1e-12
    assert all(c['kind']=='point' for c in zero_reference)
    save(out/'zero_stress_check.json',dict(waveform_bitwise_equal=True,boundaries_and_existing_fit_unchanged=True,reference_all_point_masses=True,rows=list(zero_result.rows),reference=zero_reference))
    del zero,zero_result;gc.collect()
    estimates=[];allclasses=[];allreference=[];allfits=[];allstatus=[];verification=[];sampling_checks=[]
    for seed in args.seeds:
        print(f'Seed {seed}: generating {args.symbols:,} symbols at 128 samples/UI',flush=True)
        folder=out/f'seed_{seed}';folder.mkdir(exist_ok=True)
        config=snapshot.to_dict();config['base'].update(seed=seed,n_symbols=args.symbols,samples_per_ui=128)
        current=ExperimentConfig.parse(config);(folder/'gui_config.json').write_text(current.snapshot_json,encoding='utf-8')
        w,draws=generate_stressed_waveform(current,amplitude,assignments,seed,law=args.law)
        np.savez_compressed(folder/'physical_event_stress.npz',symbol_indices=w.symbol_indices,**draws)
        if seed==args.seeds[0]:np.savez_compressed(folder/'waveform.npz',time=w.time,final=w.final,symbol_indices=w.symbol_indices,symbol_endpoint_values=w.symbol_endpoint_values,symbol_centers=w.symbol_centers,config_json=current.snapshot_json,metadata_json=json.dumps(w.metadata))
        reference=[]
        def before_fit(eye,a,events,counts):
            # This executes inside the existing extractor, before any pooled fit.
            reference.extend(reference_components(current,events,a,assignments,law=args.law))
            save(folder/'reference_before_fit.json',dict(components=reference,boundaries_ui=boundaries(reference),counts=counts,reference_computed_before_pooled_or_class_fit=True))
        print(f'Seed {seed}: extracting saved waveform crossings',flush=True)
        result=analyze_width(record(current,w),settings,before_fit=before_fit)
        # Demonstrate physical event sharing after projecting to the common clock.
        physical={};largest=0.
        for e in result.crossings:
            if e['acceptance_status']!='accepted':continue
            sid=e['source_segment_id'];offset=e['source_crossing_ui']-sid-.5
            if sid in physical:largest=max(largest,abs(offset-physical[sid]))
            physical[sid]=offset
        assert largest==0
        empirical=next(r for r in result.rows if r['estimate_type']=='empirical');pooled=next(r for r in result.rows if r['estimate_type']=='fitted')
        assert empirical['left_exclusion_rate']==empirical['right_exclusion_rate']==0
        assert empirical['left_eligible']==sum(c['count'] for c in reference if c['edge']=='left')
        aware=fit_class_aware(result.crossings,set(assignments))
        # Same accepted event identities, replaced only by their realized
        # continuous crossings. No sampled or fitted value enters these times.
        nominal={(c['edge'],c['start_level_id'],c['end_level_id']):c['nominal_time_ui'] for c in reference}
        exact_events=tuple(dict(e,crossing_time_ui=nominal[e['side'],e['start_level_id'],e['end_level_id']]+draws['perturbation_ui'][e['source_segment_id']]) for e in result.crossings)
        populations=[[e['crossing_time_ui'] for e in exact_events if e['side']==edge] for edge in ('left','right')]
        exact_result=analyze_crossing_populations(*populations,settings,run_id='stress-exact',eye_id=0,amplitude=amplitude,period=current.config.symbol_period)
        exact_aware=fit_class_aware(exact_events,set(assignments))
        lref,rref=boundaries(reference)
        for source_name,measurement,class_fit in [('interpolated',result,aware),('exact_continuous',exact_result,exact_aware)]:
            empirical_row=next(r for r in measurement.rows if r['estimate_type']=='empirical');pooled_row=next(r for r in measurement.rows if r['estimate_type']=='fitted')
            for estimator,(ell,r) in [('empirical',(empirical_row['ell_ui'],empirical_row['r_ui'])),('pooled_gaussian',(pooled_row['ell_ui'],pooled_row['r_ui'])),('experimental_class_aware',boundaries(class_fit))]:
                estimates.append(dict(seed=seed,data_source=source_name,timing_law=args.law,estimator=estimator,ell_ui=ell,r_ui=r,ell_reference_ui=lref,r_reference_ui=rref,ell_error_ui=ell-lref,r_error_ui=r-rref,EW_ui=r-ell,EW_reference_ui=rref-lref,EW_error_ui=(r-ell)-(rref-lref),left_accepted=empirical['left_accepted'],right_accepted=empirical['right_accepted']))
        for edge in ('left','right'):
            errors=np.array([e['crossing_time_ui']-x['crossing_time_ui'] for e,x in zip(result.crossings,exact_events) if e['side']==edge])
            sampling_checks.append(dict(seed=seed,edge=edge,mean_signed_interpolation_error_ui=float(errors.mean()),maximum_absolute_interpolation_error_ui=float(max(abs(errors)))))
        classes=crossing_classes(result)
        allclasses.extend(dict(c,seed=seed) for c in classes);allreference.extend(dict(c,seed=seed) for c in reference);allfits.extend(dict(c,seed=seed,data_source=name) for name,components in [('interpolated',aware),('exact_continuous',exact_aware)] for c in components);allstatus.extend(dict(c,seed=seed) for c in result.event_status)
        save(folder/'analysis.json',dict(settings=asdict(settings),rows=list(result.rows),pooled_components=list(result.components),reference=reference,class_aware_components=aware,event_status=list(result.event_status),exact_continuous_rows=list(exact_result.rows),exact_pooled_components=list(exact_result.components),exact_class_aware_components=exact_aware))
        accepted=result.crossings
        np.savez_compressed(folder/'extracted_crossings.npz',**{key:np.asarray([e[key] for e in accepted]) for key in ['source_segment_id','central_symbol_id','side','start_level_id','end_level_id','crossing_time_ui','source_crossing_ui','acceptance_status','reason']})
        exact_times=np.array([e['crossing_time_ui'] for e in exact_events])
        np.savez_compressed(folder/'continuous_crossings.npz',crossing_time_ui=exact_times,source_segment_id=np.array([e['source_segment_id'] for e in exact_events]),central_symbol_id=np.array([e['central_symbol_id'] for e in exact_events]),side=np.array([e['side'] for e in exact_events]),continuous_segment_phase_ui=exact_times-np.array([0 if e['side']=='left' else 1 for e in exact_events]))
        if seed==args.seeds[0]:
            plot(folder,result,reference,aware,seed)
            exact_plot=replace(exact_result,crossings=exact_events);plot(folder,exact_plot,reference,exact_aware,seed,filename='edge_probabilities_exact.png',data_source='Exact continuous')
        verification.append(dict(seed=seed,left_eligible=empirical['left_eligible'],right_eligible=empirical['right_eligible'],left_accepted=empirical['left_accepted'],right_accepted=empirical['right_accepted'],excluded=sum(c['excluded_count'] for c in classes),physical_transition_reuse_max_difference_ui=largest,reference_computed_before_fit=True,all_prescribed_intervals_in_valid_segment=True))
        print(f"Seed {seed}: accepted L/R {empirical['left_accepted']}/{empirical['right_accepted']}; no exclusions",flush=True)
        del w,result,accepted,draws,physical,exact_events,exact_result;gc.collect()
    summary=[];comparisons=[]
    for source_name in ['interpolated','exact_continuous']:
        for estimator in ['empirical','pooled_gaussian','experimental_class_aware']:
            rows=[r for r in estimates if r['estimator']==estimator and r['data_source']==source_name]
            for metric in ['ell','r','EW']:
                signed=np.array([r[metric+'_error_ui'] for r in rows]);errors=np.abs(signed)
                summary.append(dict(data_source=source_name,timing_law=args.law,estimator=estimator,metric=metric,seed_count=len(rows),median_absolute_error_ui=float(np.median(errors)),maximum_absolute_error_ui=float(max(errors)),mean_signed_error_ui=float(signed.mean())))
        for seed in args.seeds:
            rows={r['estimator']:r for r in estimates if r['seed']==seed and r['data_source']==source_name}
            comparisons.append(dict(seed=seed,data_source=source_name,**{f'class_aware_better_than_{other}_{edge}':abs(rows['experimental_class_aware'][edge+'_error_ui'])<abs(rows[other][edge+'_error_ui']) for other in ['empirical','pooled_gaussian'] for edge in ['ell','r']}))
    law_comparison=[]
    previous=Path(args.uniform_benchmark)/'error_summary.csv'
    if args.law=='beta22' and previous.exists():
        if out.resolve()==previous.parent.resolve():raise ValueError('Beta outputs must be separate from the uniform benchmark')
        for r in csv.DictReader(previous.open()):law_comparison.append(dict(r,timing_law='uniform',data_source=r.get('data_source','interpolated')))
        law_comparison.extend(r for r in summary if r['data_source']=='interpolated')
    tables=[RunTable.from_records(filename,sheet,rows) for filename,sheet,rows in [('boundary_estimates.csv','Boundary_Estimates',estimates),('error_summary.csv','Error_Summary',summary),('stress_assignments.csv','Stress_Assignments',selection),('crossing_classes.csv','EW_Crossing_Classes',allclasses),('reference_components.csv','Reference_Components',allreference),('class_aware_components.csv','Class_Aware_Components',allfits),('event_status.csv','EW_Event_Status',allstatus),('counts_and_checks.csv','Counts_And_Checks',verification),('seed_comparisons.csv','Seed_Comparisons',comparisons),('sampling_checks.csv','Sampling_Checks',sampling_checks),('uniform_comparison.csv','Uniform_Comparison',law_comparison)]]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    save(out/'summary.json',dict(timing_law=args.law,errors=summary,comparisons=comparisons,checks=verification,elapsed_seconds=time.monotonic()-started,experimental=True))
    lines=['# Actual waveform PAM4 timing-stress validation: '+args.law,'',f'Seeds {args.seeds}; {args.symbols:,} symbols/seed; 128 samples/UI; frozen bottom-eye amplitude {amplitude} and reference clock {settings.reference_phase_ui} UI. Empirical remains the default; pooled Gaussian component counts remain 1 per edge.','',
      '## Individual boundary errors, followed by width errors','', '| Crossings | Estimator | Metric | Median absolute error UI | Maximum absolute error UI | Mean signed error UI |','|---|---|---|---|---|---|']
    for source_name in ['interpolated','exact_continuous']:
        for metric in ['ell','r','EW']:
            for r in summary:
                if r['metric']==metric and r['data_source']==source_name:lines.append(f"| {source_name} | {r['estimator']} | {metric} | {r['median_absolute_error_ui']:.9f} | {r['maximum_absolute_error_ui']:.9f} | {r['mean_signed_error_ui']:+.9f} |")
    lines+=['','## Actual event counts','', '| Seed | Left accepted / eligible | Right accepted / eligible | Excluded |','|---|---|---|---|']
    for v in verification:lines.append(f"| {v['seed']} | {v['left_accepted']} / {v['left_eligible']} | {v['right_accepted']} / {v['right_eligible']} | {v['excluded']} |")
    lines+=['','Assignments: 3->0 and 0->3 get half-width 0.030 UI; 2->0 and 0->2 get 0.015 UI. One independent draw per physical source segment is reused on both edge projections. All other classes remain deterministic. The original endpoint-preserving piecewise affine time warp and the symbol-generation stream are unchanged.',
      '', 'For Beta(2,2), delta=h*(2*B-1), B~Beta(2,2). The configured class CDF is 3*z^2-2*z^3 for z=clip((t-tc+h)/(2*h),0,1). Deterministic classes remain exact point masses. Nominal crossing locations come from the configured continuous logistic inverse, not extraction. Reference class weights use recorded accepted counts separately for each edge. Every prescribed support is strictly inside the valid crossing segment. There are no exclusions and hence no exclusion-induced conditioning of the reference law.',
      '', 'Reference construction runs before pooled or class-aware fitting. The same reference is used for all interpolated and exact-continuous error calculations. The class-aware fitter is unchanged: sample-minimum/sample-maximum uniforms for the four declared stressed class types and sample-median exact point masses for the deterministic classes. It receives no prescribed supports and no Beta parameters. This is intentional model mismatch. Generalized inverse reference quantiles handle jumps explicitly.',
      '', 'The exact-continuous comparison uses the identical accepted event identities and class weights, replacing only crossing times by configured nominal time plus the saved realized timing perturbation. It refits all three estimators using the same functions/settings. continuous_crossings.npz retains these times beside extracted_crossings.npz; physical_event_stress.npz retains the per-source-segment offsets.',
      '', '## Class-aware wins over empirical, by boundary','']
    for source_name in ['interpolated','exact_continuous']:
        rows=[r for r in comparisons if r['data_source']==source_name]
        for edge in ['ell','r']:lines.append(f"- {source_name}, {edge}: {sum(r['class_aware_better_than_empirical_'+edge] for r in rows)}/{len(rows)} seeds")
        both=sum(r['class_aware_better_than_empirical_ell'] and r['class_aware_better_than_empirical_r'] for r in rows)
        lines.append(f'- {source_name}, both boundaries: {both}/{len(rows)} seeds')
    lines+=['','## Boundary bias and decision','']
    for source_name in ['interpolated','exact_continuous']:
        rows=[r for r in estimates if r['data_source']==source_name and r['estimator']=='experimental_class_aware']
        for metric in ['ell','r']:
            errors=[r[metric+'_error_ui'] for r in rows]
            signs='all positive' if min(errors)>0 else 'all negative' if max(errors)<0 else 'mixed signs'
            lines.append(f"- {source_name} class-aware {metric}: {signs}; signed error range [{min(errors):+.9f}, {max(errors):+.9f}] UI.")
    for source_name in ['interpolated','exact_continuous']:
        trials=[r for r in comparisons if r['data_source']==source_name]
        wins=[sum(r['class_aware_better_than_empirical_'+edge] for r in trials) for edge in ['ell','r']]
        decision='improves neither boundary in any seed' if wins==[0,0] else f'beats empirical on the left in {wins[0]} seeds and on the right in {wins[1]} seeds'
        lines.append(f'{source_name}: the unchanged point/uniform model {decision}. Interpret the signed errors above as the model-bias check; the empirical estimator remains default.')
    lines+=['','Read the two boundary biases separately before EW: opposite signs can reinforce a width error, while same-sign shifts can cancel. Compare exact-continuous and interpolated rows to determine whether the conclusion persists without sampling interpolation. The unchanged point/uniform model is experimental and empirical stays the default.']
    lines+=['','The support and zero mean are held fixed, but the law and RMS both change. Uniform shifts have RMS h/sqrt(3); Beta(2,2) shifts have RMS h/sqrt(5). For h=0.030 UI these are 0.017320508 and 0.013416408 UI, respectively; for h=0.015 UI they are 0.008660254 and 0.006708204 UI. This tests robustness to this specific bounded nonuniform stress law, not an equal-RMS shape-only change.',
      '', '## Previous uniform benchmark','']
    for r in law_comparison:
        if r['metric'] in ['ell','r']:lines.append(f"- {r['timing_law']} {r['estimator']} {r['metric']}: maximum absolute error {float(r['maximum_absolute_error_ui']):.9f} UI")
    lines+=['','Zero-stress rerun: the original clean waveform is bitwise identical and its existing empirical/pooled boundaries and EW agree within 1e-12 UI. The zero-stress reference contains only point masses.',
      '', 'All seed results, signed boundary errors, mean signed errors, counts/exclusions, supports and weights are in the CSV files and validation_results.xlsx. seed_0/edge_probabilities.png and edge_probabilities_exact.png contain all estimators and reference with 1% targets/boundaries. gui_config.json alone does not encode the experimental warp; use stress_config.json and this script.',
      '', f'Reproduce: `./.venv/Scripts/python.exe scripts/ew_waveform_stress.py --law {args.law}`.',f'Elapsed: {time.monotonic()-started:.1f} seconds.']
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print('Stress validation complete: '+str(out.resolve()),flush=True)

if __name__=='__main__':main()
