"""Independent saved-array checks for the waveform timing-stress study."""
import argparse,json,csv
from pathlib import Path
import numpy as np
from scipy.special import ndtr
from dual_tail_characterization.ew_timing_stress import probability,quantile


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='runs/ew_waveform_stress');args=p.parse_args();out=Path(args.output)
    estimates=list(csv.DictReader((out/'boundary_estimates.csv').open()));checks=[]
    for folder in sorted(out.glob('seed_*')):
        if not folder.is_dir():continue
        seed=int(folder.name.split('_')[-1]);data=json.loads((folder/'analysis.json').read_text())
        with np.load(folder/'extracted_crossings.npz') as z:events={key:z[key] for key in z.files}
        with np.load(folder/'physical_event_stress.npz') as z:draws={key:z[key] for key in z.files}
        assert np.all(events['acceptance_status']=='accepted')
        period=json.loads((folder/'gui_config.json').read_text())['base']['symbol_period']
        # Reproduce the generator's seconds-to-UI conversion, including its
        # floating-point source-clock rounding over this long capture.
        clock=((events['central_symbol_id']+.5)*period)/period-1.
        np.testing.assert_array_equal(events['crossing_time_ui'],events['source_crossing_ui']-clock)
        sources=[('interpolated',events['crossing_time_ui'],'class_aware_components','pooled_components')]
        if (folder/'continuous_crossings.npz').exists():
            with np.load(folder/'continuous_crossings.npz') as z:
                exact=z['crossing_time_ui']
                np.testing.assert_array_equal(z['source_segment_id'],events['source_segment_id'])
                np.testing.assert_array_equal(z['side'],events['side'])
            for c in data['reference']:
                mask=(events['side']==c['edge'])&(events['start_level_id']==c['start_level_id'])&(events['end_level_id']==c['end_level_id'])
                np.testing.assert_array_equal(exact[mask],c['nominal_time_ui']+draws['perturbation_ui'][events['source_segment_id'][mask]])
            sources.append(('exact_continuous',exact,'exact_class_aware_components','exact_pooled_components'))
        for source_name,times,fit_key,pooled_key in sources:
            for edge,pquantile,key in [('left',.99,'ell_ui'),('right',.01,'r_ui')]:
                mask=events['side']==edge;population=times[mask]
                reference=[c for c in data['reference'] if c['edge']==edge];fit=[c for c in data[fit_key] if c['edge']==edge]
                ref=quantile(reference,pquantile)
                assert abs(float(probability(reference,ref))-pquantile)<1e-12
                assert abs(sum(c['weight'] for c in reference)-1)<1e-12
                for c in fit:
                    a,b=map(int,c['transition_class'].split('->'));selected=mask&(events['start_level_id']==a)&(events['end_level_id']==b);x=times[selected]
                    assert c['count']==len(x)
                    assert c['weight']==len(x)/len(population)
                    expected=(x.min(),x.max()) if c['kind']=='uniform' else (np.median(x),np.median(x))
                    assert (c['low_ui'],c['high_ui'])==expected
                    if source_name=='interpolated':
                        sid=events['source_segment_id'][selected];actual=events['source_crossing_ui'][selected]-sid-.5
                        desired=draws['nominal_phase_ui'][sid]+draws['perturbation_ui'][sid]
                        checks.append(dict(seed=seed,edge=edge,transition_class=c['transition_class'],count=len(x),max_extraction_minus_continuous_crossing_ui=float(max(abs(actual-desired))),mean_extraction_minus_continuous_crossing_ui=float(np.mean(actual-desired))))
                for estimator in ['empirical','pooled_gaussian','experimental_class_aware']:
                    row=next(r for r in estimates if int(r['seed'])==seed and r['estimator']==estimator and r.get('data_source','interpolated')==source_name)
                    q=float(row[key]);error=float(row['ell_error_ui' if edge=='left' else 'r_error_ui'])
                    assert abs(q-ref-error)<1e-14
                    if estimator=='empirical':assert q==float(np.quantile(population,pquantile,method='linear'))
                    elif estimator=='experimental_class_aware':assert q==quantile(fit,pquantile)
                    else:
                        components=[c for c in data[pooled_key] if c['estimate_type']=='fitted' and c['side']==edge]
                        assert len(components)==1
                        cdf=sum(c['weight']*ndtr((q-c['mean_ui'])/c['sigma_ui']) for c in components)
                        assert abs(cdf-pquantile)<1e-11
                    assert abs((float(row['r_ui'])-float(row['ell_ui']))-float(row['EW_ui']))<1e-14
        # Each repeated physical segment has one and only one source crossing.
        ids=events['source_segment_id'];order=np.argsort(ids);same=np.diff(ids[order])==0
        assert np.all(np.diff(events['source_crossing_ui'][order])[same]==0)
    for row in csv.DictReader((out/'error_summary.csv').open()):
        selected=[r for r in estimates if r['estimator']==row['estimator'] and r.get('data_source','interpolated')==row.get('data_source','interpolated')]
        errors=np.array([float(r[row['metric']+'_error_ui']) for r in selected])
        assert abs(float(row['median_absolute_error_ui'])-np.median(abs(errors)))<1e-14
        assert abs(float(row['maximum_absolute_error_ui'])-max(abs(errors)))<1e-14
        if row.get('mean_signed_error_ui'):assert abs(float(row['mean_signed_error_ui'])-errors.mean())<1e-14
    from dual_tail_characterization.validation_workbook import RunTable
    table=RunTable.from_records('sampling_residual_checks.csv','Sampling_Residual_Checks',checks);table.write_csv(out)
    report=dict(status='pass',seeds_checked=len(set(c['seed'] for c in checks)),empirical_quantiles_reproduced=True,pooled_K1_quantile_residuals_checked=True,class_aware_supports_from_samples_only=True,reference_probabilities_checked=True,physical_event_reuse_checked=True,common_clock_projection_checked=True,boundary_and_width_exports_reconcile=True)
    (out/'output_verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':main()
