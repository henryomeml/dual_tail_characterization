"""Whole-population descriptive amplitude metrics, separate from EH/EW fits."""
from dataclasses import dataclass,asdict
import numpy as np
from .eye_timing import waveform_signature,phase_signature
from .vec import tail_based_vec,vec_metadata,vec_signature,VEC_FORMULA_VERSION

LINEARITY_SOURCE='https://www.ieee802.org/3/bs/public/16_03/healey_3bs_02_0316.pdf'
DEFINITIONS={
    'level_statistics':'Full transmitted-level populations; arithmetic mean and median; variance=sum((x-mean)**2)/N (ddof=0); no trimming or fit.',
    'amplitude_Q':'D/(sigma_lower+sigma_upper), D=mean_upper-mean_lower; dimensionless; not BER.',
    'pair_SNR':'D**2/(var_lower+var_upper); pair_SNR_dB=10*log10(pair_SNR); not SNDR or a tail guarantee.',
    'tail_based_VEC_dB':'vec_log_factor*log10(D/EH): 20 for explicit electrical_voltage with common impedance; 10 for explicit calibrated linear_optical_power (including calibrated proportional voltage). Unknown quantity unavailable. Positive D and signed full-quantile EH required; descriptive, not standardized compliance VEC.',
    'minimum_normalized_level_spacing':'min(D_i / ((mean_last-mean_first)/(n-1))); not an industry RLM implementation.',
    'endpoint_PAM4_linearity':'A=mu3-mu0; mid=(mu0+mu3)/2; E1=(mu1-mid)/A; E2=(mu2-mid)/A; min(-6*E1,6*E2,2+6*E1,2-6*E2).',
    'linearity_normalization':'ES1=-2*E1, ES2=2*E2, matching the linked IEEE task-force contribution algebra; ideal value 1.',
    'linearity_sampling_departure':'Reference uses PRBS13Q central captured sample per UI. Here: saved-waveform linear interpolation at converged shared phase, arbitrary configured pattern; descriptive, not standardized RLM.',
    'optical':'Only explicit calibrated linear_optical_power metadata with units W or mW. OMA=mean_last-mean_first; ER=mean_last/mean_first, ER_dB=10*log10(ER), positive outer powers.',
    'nonfinite_encoding':'Positive infinity: numeric null with positive_infinity_zero_noise status; undefined/unavailable: numeric null with reason. No variance floor.'}


def phase_populations(record,phase):
    """Identical time, mask, labels and linear interpolation to final empirical EH."""
    w=record.data.waveform;c=record.snapshot.config
    local_phase=phase-.5
    times=(np.arange(c.n_symbols)+local_phase)*c.symbol_period
    valid=(times>=w.valid_interval[0])&(times<=w.valid_interval[1])&(times>=w.time[0])&(times<=w.time[-1])
    ids=np.flatnonzero(valid);values=np.interp(times[valid],w.time,w.final);labels=w.symbol_indices[valid]
    return [values[labels==j] for j in range(len(c.levels))],ids


def summarize_levels(samples,unit):
    rows=[]
    for j,values in enumerate(samples):
        x=np.asarray(values,dtype=float)
        if x.ndim!=1 or not np.all(np.isfinite(x)):raise ValueError('Level observations must be finite vectors')
        rows.append(dict(level_id=j,sample_count=len(x),mean=float(np.mean(x)) if len(x) else None,
            median=float(np.median(x)) if len(x) else None,variance=float(np.var(x,ddof=0)) if len(x) else None,
            standard_deviation=float(np.std(x,ddof=0)) if len(x) else None,amplitude_unit=unit,
            variance_unit=unit+'**2',variance_ddof=0,status='available' if len(x) else 'absent_level'))
    return rows


def moment_metrics(levels,eh_rows,*,unit,calibration=None,power_statistics=None,amplitude_quantity=None,common_impedance_reference=None):
    """Reusable parameter-free moment formulas; supports exact fixture inputs."""
    if len(levels)<2 or len(eh_rows)!=len(levels)-1:raise ValueError('One EH row per adjacent pair required')
    for row in levels:
        if isinstance(row['sample_count'],bool) or not isinstance(row['sample_count'],(int,np.integer)) or row['sample_count']<0:raise ValueError('Nonnegative integer sample count required')
        if row['sample_count']:
            if any(row[k] is None or not np.isfinite(row[k]) for k in ('mean','median','variance','standard_deviation')):raise ValueError('Finite full-level moments required')
            if min(row['variance'],row['standard_deviation'])<0 or (row['variance']==0)!=(row['standard_deviation']==0) or not np.isclose(row['standard_deviation']**2,row['variance'],rtol=1e-12,atol=0):raise ValueError('Inconsistent nonnegative variance and standard deviation')
    convention=vec_metadata(unit=unit,amplitude_quantity=amplitude_quantity,common_impedance_reference=common_impedance_reference,calibration=calibration)
    means=[r['mean'] if r['sample_count'] else None for r in levels]
    complete=all(v is not None for v in means)
    spacings=[means[i+1]-means[i] if means[i] is not None and means[i+1] is not None else None for i in range(len(means)-1)]
    if any(d is not None and not np.isfinite(d) for d in spacings):raise ValueError('Amplitude spacing overflow; rescale input units')
    ordered=complete and all(d>0 for d in spacings)
    span=means[-1]-means[0] if means[0] is not None and means[-1] is not None else None
    if span is not None and not np.isfinite(span):raise ValueError('Outer span overflow; rescale input units')
    average=span/(len(means)-1) if span is not None else None
    normalized=[d/average if d is not None and average is not None and average>0 else None for d in spacings]
    eyes=[]
    for i,eh in enumerate(eh_rows):
        lower,upper=levels[i:i+2];d=spacings[i];height=eh['EH']
        if height is not None and not np.isfinite(height):raise ValueError('EH must be finite or unavailable')
        row=dict(eye_id=i,EH=height,mean_spacing=d,amplitude_unit=unit,
            alpha_lower=eh.get('alpha_lower'),alpha_upper=eh.get('alpha_upper'),EH_estimator=eh.get('estimate_type','empirical'),
            EH_quantile_convention=eh.get('quantile_convention','NumPy linear / Hyndman-Fan type 7'),EH_tail_support_status=eh.get('tail_support_status','supported'),
            lower_sample_count=lower['sample_count'],upper_sample_count=upper['sample_count'],
            amplitude_Q=None,pair_SNR=None,pair_SNR_dB=None,tail_based_VEC_dB=None,
            amplitude_Q_status='absent_level',pair_SNR_status='absent_level',pair_SNR_dB_status='absent_level',VEC_status='unavailable',
            level_ordering='increasing' if d is not None and d>0 else 'invalid' if d is not None else 'unavailable')
        if d is not None and d>0:
            sd=lower['standard_deviation']+upper['standard_deviation'];var=lower['variance']+upper['variance']
            if sd==0:
                row.update(amplitude_Q_status='positive_infinity_zero_noise',pair_SNR_status='positive_infinity_zero_noise',pair_SNR_dB_status='positive_infinity_zero_noise')
            else:
                row.update(amplitude_Q=d/sd,pair_SNR=d*d/var,pair_SNR_dB=10*(2*np.log10(d)-np.log10(var)),amplitude_Q_status='available',pair_SNR_status='available',pair_SNR_dB_status='available')
                for key in ('amplitude_Q','pair_SNR','pair_SNR_dB'):
                    if not np.isfinite(row[key]):row[key]=None;row[key+'_status']='positive_infinity_numeric_range'
        elif d is not None:
            for key in ('amplitude_Q_status','pair_SNR_status','pair_SNR_dB_status','VEC_status'):row[key]='invalid_level_ordering'
        row.update(tail_based_vec(d,height,unit=unit,amplitude_quantity=amplitude_quantity,common_impedance_reference=common_impedance_reference,calibration=calibration,tail_support=row['EH_tail_support_status']))
        row['status']='invalid_level_ordering' if d is not None and d<=0 else 'absent_level' if d is None else 'available; see individual metric statuses'
        eyes.append(row)
    signal=dict(level_count=len(means),amplitude_unit=unit,level_ordering='increasing' if ordered else 'invalid' if complete else 'unavailable',
        outer_level_span=span,average_adjacent_spacing=average,adjacent_spacings=spacings,normalized_spacings=normalized,
        minimum_normalized_level_spacing=min(normalized) if ordered else None,spacing_status='available' if ordered else 'invalid_or_missing_levels',
        endpoint_PAM4_linearity=None,endpoint_PAM4_linearity_status='not_applicable_non_PAM4' if len(means)!=4 else 'invalid_or_missing_levels',
        endpoint_midpoint=None,E1=None,E2=None,linearity_label='endpoint-based PAM4 linearity diagnostic (not standardized RLM)',
        linearity_source=LINEARITY_SOURCE,measurement_procedure='descriptive refined-phase full populations; no standards-compliance claim')
    if len(means)==4 and ordered:
        mid=(means[0]+means[3])/2;e1=(means[1]-mid)/span;e2=(means[2]-mid)/span
        signal.update(endpoint_midpoint=mid,E1=e1,E2=e2,endpoint_PAM4_linearity=min(-6*e1,6*e2,2+6*e1,2-6*e2),endpoint_PAM4_linearity_status='available_descriptive')
    signal.update(convention)
    power_statistics=power_statistics or {};calibration=calibration or {}
    enabled=(calibration.get('quantity')=='linear_optical_power' and calibration.get('calibrated') is True and unit in ('W','mW') and bool(calibration.get('provenance','').strip()))
    signal.update(optical_status='enabled_descriptive' if enabled else 'unavailable: requires explicit calibrated linear optical power (W or mW)',
        optical_calibration=calibration,OMA_outer=None,OMA_status='incompatible_or_uncalibrated_units',ER=None,ER_dB=None,ER_status='incompatible_or_uncalibrated_units')
    for name in ('acquired_waveform_mean_power','phase_selected_mean_power','nominal_symbol_center_mean_power'):
        signal[name]=power_statistics.get(name) if enabled else None
        signal[name+'_status']='available' if enabled and power_statistics.get(name) is not None else 'unavailable'
    signal['power_averaging_populations']=power_statistics.get('populations',{})
    if enabled:
        signal.update(OMA_outer=span if ordered else None,OMA_status='available' if ordered else 'invalid_or_missing_levels',ER_status='nonpositive_or_missing_outer_powers')
        if ordered and means[0]>0 and means[-1]>0:
            signal.update(ER=means[-1]/means[0],ER_dB=float(10*(np.log10(means[-1])-np.log10(means[0]))),ER_status='available')
            if not np.isfinite(signal['ER']):signal.update(ER=None,ER_status='positive_infinity_numeric_range')
        for name in ('acquired_waveform_mean_power','phase_selected_mean_power','nominal_symbol_center_mean_power'):
            if signal[name] is not None and signal[name]<0:signal[name]=None;signal[name+'_status']='invalid_negative_mean_power'
        if power_statistics.get('negative_sample_count',0) or any(mu is not None and mu<0 for mu in means):
            signal['optical_status']='invalid_negative_power_samples'
            for key in ('OMA_outer','ER','ER_dB','acquired_waveform_mean_power','phase_selected_mean_power','nominal_symbol_center_mean_power'):signal[key]=None
            for key in ('OMA_status','ER_status','acquired_waveform_mean_power_status','phase_selected_mean_power_status','nominal_symbol_center_mean_power_status'):signal[key]='invalid_negative_power_samples'
    return eyes,signal


@dataclass(frozen=True)
class AmplitudeResult:
    run_id: str
    source_signature: str
    task1_signature: str
    metadata: dict
    eyes: tuple
    levels: tuple
    signal: dict


def compute_amplitude_metrics(record,progress=lambda message:None):
    sp=getattr(record,'shared_phase_result',None)
    if sp is None or sp.status!='converged' or sp.settings!=record.shared_phase_settings or sp.run_id!=record.run_id:raise ValueError('Recompute a valid converged shared phase for this saved run first')
    source=waveform_signature(record)
    if source!=sp.source_signature:raise ValueError('Task 1 waveform provenance changed; recompute shared phase')
    c=record.snapshot.config;final=sorted([r for r in sp.eyes if r['stage']=='final'],key=lambda r:r['eye_id'])
    if [r['eye_id'] for r in final]!=list(range(len(c.levels)-1)):raise ValueError('Incomplete final Task 1 eyes')
    progress('Extracting full final-EH level populations from saved waveform')
    samples,ids=phase_populations(record,sp.final_phase_ui);levels=summarize_levels(samples,c.amplitude_unit)
    # Verify the sampling contract against authoritative final EH; never replace it.
    for i,row in enumerate(final):
        for level,count,key,p in ((i,'lower_sample_count','lower_boundary',1-sp.settings.alpha_lower),(i+1,'upper_sample_count','upper_boundary',sp.settings.alpha_upper)):
            if len(samples[level])!=row[count]:raise ValueError('Task 1 amplitude population count mismatch')
            if len(samples[level]) and row[key] is not None and not np.isclose(np.quantile(samples[level],p,method='linear'),row[key],rtol=0,atol=1e-12*max(1,abs(row[key]))):raise ValueError('Task 1 amplitude population boundary mismatch')
    w=record.data.waveform;mask=(w.time>=w.valid_interval[0])&(w.time<=w.valid_interval[1]);acquired=w.final[mask]
    nominal,_=phase_populations(record,1.);selected=np.concatenate(samples);nominal=np.concatenate(nominal)
    powers=dict(acquired_waveform_mean_power=float(acquired.mean()) if len(acquired) else None,
        phase_selected_mean_power=float(selected.mean()) if len(selected) else None,nominal_symbol_center_mean_power=float(nominal.mean()) if len(nominal) else None,
        negative_sample_count=int(np.sum(acquired<0))+int(np.sum(selected<0)),
        populations=dict(acquired_waveform=dict(rule='arithmetic mean of all saved uniform-grid vertices in valid_interval; guards excluded',sample_count=len(acquired),start_seconds=float(w.time[mask][0]) if len(acquired) else None,end_seconds=float(w.time[mask][-1]) if len(acquired) else None),
            phase_selected=dict(rule='one interpolated observation per valid labeled symbol at shared phase; observed occurrence weights',sample_count=len(selected),common_phase_ui=sp.final_phase_ui),
            nominal_symbol_center=dict(rule='one interpolated observation per valid labeled symbol at nominal common phase 1 UI',sample_count=len(nominal),common_phase_ui=1.)))
    progress('Computing amplitude Q, pair SNR, tail-based closure and descriptive linearity')
    raw=record.snapshot.to_dict()
    convention=vec_metadata(unit=c.amplitude_unit,amplitude_quantity=raw.get('amplitude_quantity'),common_impedance_reference=raw.get('common_impedance_reference'),calibration=raw.get('amplitude_calibration'))
    eyes,signal=moment_metrics(levels,final,unit=c.amplitude_unit,calibration=raw.get('amplitude_calibration'),power_statistics=powers,amplitude_quantity=raw.get('amplitude_quantity'),common_impedance_reference=raw.get('common_impedance_reference'))
    common=dict(run_id=record.run_id,shared_phase_ui=sp.final_phase_ui,measurement_phase_after_boundary_ui=sp.final_phase_ui-.5,
        amplitude_unit=c.amplitude_unit,estimator='empirical_full_population',variance_ddof=0,alpha_lower=sp.settings.alpha_lower,alpha_upper=sp.settings.alpha_upper,
        task1_signature=phase_signature(sp),source_signature=source,sampling_window='single interpolated phase; no phase averaging or tail truncation')
    metadata=dict(common,**{k:v for k,v in convention.items() if k not in common},metric_source_signature=vec_signature(source,phase_signature(sp),convention),definitions=DEFINITIONS,linearity_source=LINEARITY_SOURCE,task1_settings=asdict(sp.settings),
        task1_fresh_midpoint_residual_ui=sp.final_midpoint_residual_ui,valid_observations=len(ids))
    return AmplitudeResult(record.run_id,source,phase_signature(sp),metadata,tuple(dict(common,**r) for r in eyes),tuple(dict(common,**r) for r in levels),dict(common,**signal))


def current_amplitude_metrics(record):
    result=getattr(record,'amplitude_result',None);sp=getattr(record,'shared_phase_result',None)
    raw=record.snapshot.to_dict() if result else {}
    expected=vec_metadata(unit=record.snapshot.config.amplitude_unit,amplitude_quantity=raw.get('amplitude_quantity'),common_impedance_reference=raw.get('common_impedance_reference'),calibration=raw.get('amplitude_calibration')) if result else {}
    return result if result and result.metadata.get('vec_formula_version')==VEC_FORMULA_VERSION and result.metadata.get('metric_source_signature')==vec_signature(result.source_signature,result.task1_signature,expected) and sp and sp.settings==record.shared_phase_settings and sp.status=='converged' and result.run_id==record.run_id and result.task1_signature==phase_signature(sp) else None


def amplitude_tables(result):
    from .experiment_backend import TableData
    definitions=dict(definitions=DEFINITIONS,linearity_source=LINEARITY_SOURCE)
    return tuple(TableData.records(file,sheet,rows,kind='empirical descriptive amplitude metrics; no BER conversion') for file,sheet,rows in [
        ('eye_amplitude_metrics.csv','Eye_Amplitude_Metrics',[dict(r,**definitions) for r in result.eyes] if result else []),
        ('level_amplitude_summary.csv','Level_Amplitude_Summary',result.levels if result else []),
        ('signal_amplitude_summary.csv','Signal_Amplitude_Summary',[dict(result.signal,**definitions)] if result else [])])
