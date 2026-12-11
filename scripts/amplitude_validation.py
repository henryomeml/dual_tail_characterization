"""Task 3 on archived Tasks 1/2 waveforms; no new waveform simulation."""
import argparse,json,math
from dataclasses import fields,replace,asdict
from pathlib import Path
from types import MappingProxyType
import numpy as np
from dual_tail_characterization.config import Config
from dual_tail_characterization.waveform import Waveform
from dual_tail_characterization.experiment_config import ExperimentConfig
from dual_tail_characterization.experiment_backend import RunData,TableData
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.shared_phase import SharedPhaseResult,SharedPhaseSettings
from dual_tail_characterization.eye_timing import EyeTimingResult,current_eye_timing,waveform_signature,phase_signature
from dual_tail_characterization.amplitude_metrics import compute_amplitude_metrics,phase_populations,moment_metrics,summarize_levels,amplitude_tables,DEFINITIONS,LINEARITY_SOURCE
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def load_saved_record(source,output):
    source=Path(source);snap=ExperimentConfig.parse(json.loads((source/'gui_config.json').read_text(encoding='utf-8')))
    with np.load(source/'waveform.npz',allow_pickle=False) as archive:
        values={f.name:archive[f.name].copy() for f in fields(Waveform) if f.name in archive}
        values.update(config=Config(**json.loads(str(archive['config_json']))),metadata=json.loads(str(archive['metadata_json'])),valid_interval=tuple(archive['valid_interval']))
        w=Waveform(**values);arrays={key[len('experiment_'):]:archive[key].copy() for key in archive.files if key.startswith('experiment_')}
    for a in [*arrays.values(),*(v for v in vars(w).values() if isinstance(v,np.ndarray))]:a.flags.writeable=False
    data=RunData(snap.mode,w,MappingProxyType(arrays),(),f'Archived saved waveform from {source}; no regeneration')
    raw=json.loads((source/'shared_phase_analysis.json').read_text(encoding='utf-8'));raw['settings']=SharedPhaseSettings(**raw['settings'])
    for key in ('iterations','eyes','minimum_eye_changes'):raw[key]=tuple(raw[key])
    sp=SharedPhaseResult(**raw)
    raw=json.loads((source/'eye_timing_analysis.json').read_text(encoding='utf-8'))
    raw['rows']=tuple(raw['rows']);raw['skew']=tuple(raw['skew']);timing=EyeTimingResult(**raw)
    r=RunRecord(sp.run_id,'archived-task3',snap,PlotSettings(view='2UI eye',time_bins_per_ui=64,max_traces=40),str(output),'complete','archived',data=data,shared_phase_settings=sp.settings,shared_phase_result=sp,eye_timing_result=timing)
    assert waveform_signature(r)==sp.source_signature==timing.waveform_signature
    assert phase_signature(sp)==timing.task1_signature and current_eye_timing(r) is timing
    return r


def formula_fixtures():
    def level_rows(means,sd):
        return [dict(level_id=i,sample_count=100,mean=float(mu),median=float(mu),variance=float(s*s),standard_deviation=float(s)) for i,(mu,s) in enumerate(zip(means,sd))]
    def eh_rows(values):return [dict(EH=v,alpha_lower=.01,alpha_upper=.01,tail_support_status='not_applicable_formula_fixture',estimate_type='supplied_formula_fixture_EH',quantile_convention='not applicable: supplied formula input') for v in values]
    results=[]
    for name,means,sd,heights in [('equal',[0,1,2,3],[.1]*4,[.6]*3),('unequal_noise',[0,1,2,3],[.1,.2,.3,.4],[.4]*3),('unequal_spacing',[0,.9,2.1,3],[.1]*4,[.5]*3),('closed',[0,1,2,3],[.1]*4,[-.1,.5,.5]),('zero_noise',[0,1,2,3],[0]*4,[1]*3),('invalid_order',[0,2,1,3],[.1]*4,[.5]*3)]:
        # Formula EH is a supplied input, not a tail estimate; support is assumed only for evaluating the VEC algebra.
        eh=eh_rows(heights)
        for row in eh:row['tail_support_status']='supported'
        eyes,signal=moment_metrics(level_rows(means,sd),eh,unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='Common fixed impedance for supplied electrical fixture');results.append(dict(case=name,means=means,sigmas=sd,levels=level_rows(means,sd),eyes=eyes,signal=signal))
        for i,row in enumerate(eyes):
            d=means[i+1]-means[i]
            if d>0 and sd[i]+sd[i+1]>0:
                assert math.isclose(row['amplitude_Q'],d/(sd[i]+sd[i+1]),rel_tol=1e-14)
                assert math.isclose(row['pair_SNR'],d*d/(sd[i]**2+sd[i+1]**2),rel_tol=1e-14)
        if name=='equal':assert all(math.isclose(row['amplitude_Q'],5) and math.isclose(row['pair_SNR'],50) for row in eyes);assert signal['normalized_spacings']==[1,1,1]
        if name=='closed':assert eyes[0]['VEC_status']=='closed' and eyes[0]['tail_based_VEC_dB'] is None
        if name=='zero_noise':assert all(row['amplitude_Q_status']=='positive_infinity_zero_noise' for row in eyes)
        if name=='invalid_order':assert eyes[1]['pair_SNR'] is None
    mixed=summarize_levels([[-2,0,2,4,2,4,2,4]],'V')[0]
    assert mixed['mean']==2 and mixed['variance']==4;results.append(dict(case='mixed_full_population',weights=[.25,.75],component_means=[-1,3],component_variances=[1,1],observations=[-2,0,2,4,2,4,2,4],sample_statistics=mixed))
    power_populations=dict(acquired_waveform=[1,2,2,3,4],phase_selected=[.9,1.1,1.9,2.1,2.9,3.1,3.9,4.1],nominal_symbol_center=[1,2,3,4.4])
    power={key+'_mean_power':math.fsum(values)/len(values) for key,values in power_populations.items()}
    power['populations']={key:dict(rule='explicit calibrated mW numerical fixture observations',sample_count=len(values)) for key,values in power_populations.items()}
    calibration=dict(quantity='linear_optical_power',calibrated=True,provenance='exact linear mW formula fixture; no instrument or standard procedure claimed')
    optical_eh=eh_rows([.5]*3)
    for row in optical_eh:row['tail_support_status']='supported'
    eyes,signal=moment_metrics(level_rows([1,2,3,4],[.1]*4),optical_eh,unit='mW',calibration=calibration,power_statistics=power)
    assert signal['OMA_outer']==3 and signal['ER']==4 and math.isclose(signal['ER_dB'],10*math.log10(4))
    results.append(dict(case='calibrated_optical_fixture',levels=level_rows([1,2,3,4],[.1]*4),power_populations=power_populations,eyes=eyes,signal=signal))
    return results


def export_fixture_tables(out,fixtures):
    from types import SimpleNamespace
    for fixture in fixtures:
        if 'eyes' not in fixture:continue
        folder=Path(out)/'formula_fixtures'/fixture['case'];folder.mkdir(parents=True,exist_ok=True)
        meta=dict(run_id='formula_'+fixture['case'],parameter_origin='supplied analytic moments and EH inputs; no waveform',estimator='analytic_formula_fixture')
        result=SimpleNamespace(eyes=[dict(row,**meta) for row in fixture['eyes']],levels=[dict(row,amplitude_unit='mW' if fixture['case']=='calibrated_optical_fixture' else 'V',sample_count_status='illustrative count for prescribed moment inputs',**meta) for row in fixture['levels']],signal=dict(fixture['signal'],**meta))
        tables=[t.export_table() for t in amplitude_tables(result)]
        for table in tables:table.write_csv(folder)
        write_workbook(tables,folder)


def verify_outputs(out):
    from openpyxl import load_workbook
    checks=[]
    for case in ('symmetric','separated'):
        folder=Path(out)/case;result=json.loads((folder/'amplitude_analysis.json').read_text(encoding='utf-8'))
        provenance=json.loads((folder/'source_saved_run.json').read_text(encoding='utf-8'));source=Path(provenance['directory'])
        for name in ('shared_phase_analysis.json','eye_timing_analysis.json'):
            assert json.loads((folder/name).read_text(encoding='utf-8'))==json.loads((source/name).read_text(encoding='utf-8'))
        with np.load(folder/'waveform.npz') as new,np.load(source/'waveform.npz') as old:
            for key in ('time','ideal','noiseless','final','symbol_indices','symbol_endpoint_values'):np.testing.assert_array_equal(new[key],old[key])
        book=load_workbook(folder/'validation_results.xlsx',read_only=True,data_only=True)
        assert {'Eye_Amplitude_Metrics','Level_Amplitude_Summary','Signal_Amplitude_Summary','Shared_Phase_Settings','Shared_Phase_Iterations','Shared_Phase_Eyes','Eye_Timing_Geometry','Eye_Timing_Skew'}<=set(book.sheetnames)
        for sheet,rows in [('Eye_Amplitude_Metrics',result['eyes']),('Level_Amplitude_Summary',result['levels']),('Signal_Amplitude_Summary',[result['signal']])]:
            cells=list(book[sheet].values);headers=cells[0]
            for cells,row in zip(cells[1:],rows):
                actual=dict(zip(headers,cells))
                for key,value in row.items():
                    if isinstance(value,(float,int)) and not isinstance(value,bool):assert math.isclose(float(actual[key]),value,rel_tol=1e-12,abs_tol=1e-14),(case,key)
        book.close();checks.append(dict(case=case,workbook_JSON_agreement=True,Task1_and_Task2_JSON_unchanged=True,waveform_arrays_unchanged=True))
    (Path(out)/'output_verification.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
    return checks


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='runs/amplitude_validation_vec_v2');p.add_argument('--symmetric-run',default='runs/eye_timing_validation/symmetric');p.add_argument('--separated-run',default='runs/separated_eye_centers');args=p.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True);summaries=[];checks=[]
    fixtures=formula_fixtures();(out/'formula_fixtures.json').write_text(json.dumps(fixtures,indent=2,allow_nan=False),encoding='utf-8');export_fixture_tables(out,fixtures)
    for name,source in [('symmetric',args.symmetric_run),('separated',args.separated_run)]:
        print(name,flush=True);r=load_saved_record(source,out/name);wave=r.data.waveform.final.copy();sp=r.shared_phase_result;timing=r.eye_timing_result
        result=compute_amplitude_metrics(r);samples,_=phase_populations(r,sp.final_phase_ui)
        for j,values in enumerate(samples):
            # Independent scalar reductions over exactly the saved phase observations.
            mean=math.fsum(map(float,values))/len(values);variance=math.fsum((float(v)-mean)**2 for v in values)/len(values)
            checks.extend([dict(case=name,quantity='mean',level_id=j,measured=result.levels[j]['mean'],reference=mean,error=result.levels[j]['mean']-mean),dict(case=name,quantity='variance',level_id=j,measured=result.levels[j]['variance'],reference=variance,error=result.levels[j]['variance']-variance)])
            assert math.isclose(mean,result.levels[j]['mean'],rel_tol=1e-13,abs_tol=1e-14) and math.isclose(variance,result.levels[j]['variance'],rel_tol=1e-13,abs_tol=1e-14)
        assert r.shared_phase_result is sp and r.eye_timing_result is timing
        assert all(row['EH']==next(v['EH'] for v in sp.eyes if v['stage']=='final' and v['eye_id']==row['eye_id']) for row in result.eyes)
        assert result.signal['ER'] is None and result.signal['OMA_outer'] is None
        summaries.append(dict(case=name,source_directory=str(source),shared_phase_ui=sp.final_phase_ui,source_run_id=r.run_id,
            amplitude_Q=[v['amplitude_Q'] for v in result.eyes],pair_SNR=[v['pair_SNR'] for v in result.eyes],pair_SNR_dB=[v['pair_SNR_dB'] for v in result.eyes],VEC_dB=[v['tail_based_VEC_dB'] for v in result.eyes],VEC_status=[v['VEC_status'] for v in result.eyes],vec_convention=result.metadata['vec_convention'],vec_log_factor=result.metadata['vec_log_factor'],vec_formula_version=result.metadata['vec_formula_version'],
            outer_level_span=result.signal['outer_level_span'],normalized_spacings=result.signal['normalized_spacings'],minimum_normalized_level_spacing=result.signal['minimum_normalized_level_spacing'],endpoint_PAM4_linearity=result.signal['endpoint_PAM4_linearity'],optical_status=result.signal['optical_status']))
        extra=TableData.records('amplitude_independent_checks.csv','Amplitude_Independent_Checks',[v for v in checks if v['case']==name])
        r=replace(r,amplitude_result=result,data=replace(r.data,tables=(extra,)));export_run(r)
        np.testing.assert_array_equal(wave,r.data.waveform.final)
        assert r.shared_phase_result is sp and r.eye_timing_result is timing
        (Path(r.output_directory)/'source_saved_run.json').write_text(json.dumps(dict(directory=str(source),run_id=r.run_id,waveform_signature=result.source_signature,Task1_and_Task2_unchanged=True),indent=2),encoding='utf-8')
    tables=[RunTable.from_records('validation_summary.csv','Amplitude_Validation',summaries),RunTable.from_records('independent_checks.csv','Independent_Moment_Checks',checks)]
    for table in tables:table.write_csv(out)
    write_workbook(tables,out);(out/'summary.json').write_text(json.dumps(summaries,indent=2),encoding='utf-8')
    lines=['# Task 3 amplitude validation','', 'Existing symmetric and separated-center waveform archives, converged Task 1 results and Task 2 timing results were loaded directly. No waveform simulation or refinement was rerun. Source signatures and Task 1 signatures were checked. Task 1/2 objects, signed EH and saved waveform arrays remained unchanged.',
        '', '## Conventions and primary source','',
        'No previous amplitude Q, pair SNR, tail VEC or level-linearity definitions existed in the project. Existing EH remains a full empirical linear-quantile result. Whole-level ddof=0 is compatible with the existing sample/MLE variance convention; it is not a tail-specific or component-selected variance. No fitting is used for these metrics.',
        '',*[f'- **{k}**: {v}' for k,v in DEFINITIONS.items()],
        '',f'Primary normalization reference: [IEEE P802.3bs task-force contribution, March 2016, proposed transmitter linearity/mean-level measurement]({LINEARITY_SOURCE}). ES1=-2E1 and ES2=2E2 transform its four-term formula exactly into the requested expression. This is a primary task-force contribution, not a claim that the current finalized standard procedure is implemented. The reference uses PRBS13Q and central captured samples; this project uses the configured pattern and refined-phase linear interpolation. Therefore the label is endpoint-based PAM4 linearity diagnostic, not standardized RLM.',
        '', '## Integrated finite-sample results','', '| Case | Eye | EH | Amplitude Q | Pair SNR | Pair SNR dB | Tail VEC dB |','|---|---|---|---|---|---|---|']
    for s in summaries:
        data=json.loads((out/s['case']/'amplitude_analysis.json').read_text(encoding='utf-8'))
        for row in data['eyes']:lines.append(f"| {s['case']} | {row['eye_id']} | {row['EH']:.8f} | {row['amplitude_Q']:.8f} | {row['pair_SNR']:.8f} | {row['pair_SNR_dB']:.8f} | {format(row['tail_based_VEC_dB'],'.8f') if row['tail_based_VEC_dB'] is not None else row['VEC_status']} |")
        lines+=['',f"VEC convention: {data['metadata']['vec_convention']}; factor {data['metadata']['vec_log_factor']}; version {data['metadata']['vec_formula_version']}."]
        lines+=['',f"{s['case']}: normalized spacings {s['normalized_spacings']}; minimum normalized spacing {s['minimum_normalized_level_spacing']:.9f}; endpoint PAM4 diagnostic {s['endpoint_PAM4_linearity']:.9f}. Optical metrics unavailable because these are electrical V data.",'']
    lines+=['','## Exact fixtures versus samples','',
        'formula_fixtures.json records deterministic inputs and exact expected identities: equal spacing/noise, unequal noise, unequal spacing, mixed full-population variance, closed EH, zero noise, invalid ordering and calibrated optical power. Mixed weights 1/4 and 3/4, component means -1 and 3 and variances 1 give full mean 2 and variance 4; each within-component variance alone would miss the between-population spread. Calibrated optical means [1,2,3,4] mW give OMA 3 mW and ER 4 (6.020599913 dB). Optical averaging populations are separately named; these power averages are an illustrative numerical fixture, not a new optical waveform simulation.',
        'Archived finite-waveform moments are independently checked with scalar compensated sums. They need not equal configured population parameters; shifts, overlap, interpolation and finite sampling affect observed full-level moments. No Q-to-BER inference is made. The two linearity summaries are separate, including fixtures where they differ.',
        '', '## Reproduction','', '`.\\.venv\\Scripts\\python.exe scripts\\amplitude_validation.py`','', '`.\\.venv\\Scripts\\python.exe -m pytest tests/test_amplitude_metrics.py tests/test_eye_timing.py tests/test_shared_phase.py -q -p no:cacheprovider`','', '`.\\.venv\\Scripts\\python.exe scripts\\amplitude_gui_smoke.py`','',
        'GUI: run_gui.bat → generate or select a saved continuous run → Shared Phase / Refine shared phase → Amplitude Metrics / Compute amplitude metrics. Optical summaries require unit W or mW and explicit provenance in the calibrated-linear-optical-power General field before generation. Editing a draft never changes an already saved run. JSON can explicitly carry amplitude_calibration={quantity:linear_optical_power, calibrated:true, provenance:<description>}.']
    verify_outputs(out)
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print(json.dumps(summaries,indent=2))

if __name__=='__main__':main()
