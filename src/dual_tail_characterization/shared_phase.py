"""Retained-center, undamped shared-phase refinement on a saved waveform.

Measurement coordinates are common 2UI clock coordinates; display offset is
never read. Common phase t maps to the existing symbol phase t-0.5, without
modulo wrapping. Existing EH/EW numerical estimators are reused unchanged.
"""
from dataclasses import dataclass,asdict
from types import SimpleNamespace
import numbers
import numpy as np
from .eye_height import EHSettings,analyze_run
from .eye_width import EWSettings,analyze_width


@dataclass(frozen=True)
class SharedPhaseSettings:
    initial_phase_ui: float=1.
    alpha_lower: float=.01
    alpha_upper: float=.01
    alpha_left: float=.01
    alpha_right: float=.01
    phase_tolerance_ui: float=1e-4
    amplitude_midpoint_tolerance: float=1e-4  # multiple of selected nominal spacing
    max_iterations: int=20
    min_tail_observations: float=10.
    min_accepted: int=20
    max_exclusion_rate: float=.01

    def __post_init__(self):
        for key,value in asdict(self).items():
            if isinstance(value,bool) or not isinstance(value,numbers.Real) or not np.isfinite(value):raise ValueError(f'{key} must be finite numeric')
        for key in ('max_iterations','min_accepted'):
            if not isinstance(getattr(self,key),numbers.Integral):raise ValueError(f'{key} must be an integer')
        if self.max_iterations<1 or self.min_accepted<2:raise ValueError('positive iteration limit and at least two accepted crossings required')
        if min(self.phase_tolerance_ui,self.amplitude_midpoint_tolerance)<=0 or self.min_tail_observations<1:raise ValueError('positive tolerances and tail support >=1 required')
        if not 0<=self.max_exclusion_rate<=1:raise ValueError('exclusion limit must lie in [0,1]')
        if any(not 0<getattr(self,key)<.5 for key in ('alpha_lower','alpha_upper','alpha_left','alpha_right')):raise ValueError('tail probabilities must lie in (0,0.5)')


@dataclass(frozen=True)
class SharedPhaseResult:
    settings: SharedPhaseSettings
    run_id: str
    status: str
    reason: str
    center_eye_id: int | None
    final_min_eye_id: int | None
    initial_phase_ui: float
    final_phase_ui: float | None
    iteration_count: int
    final_midpoint_residual_ui: float | None
    amplitude_tolerance_absolute: float | None
    iterations: tuple=()
    eyes: tuple=()
    minimum_eye_changes: tuple=()
    source_signature: str | None=None


def phase_eyes(record,phase,settings):
    """Existing saved-sample linear interpolation and transmitted-symbol labels."""
    eh=analyze_run(record,EHSettings(phase_ui=phase-.5,alpha_lower=settings.alpha_lower,alpha_upper=settings.alpha_upper,min_tail_observations=settings.min_tail_observations))
    return [dict(r,common_phase_ui=phase,estimator='empirical',sampling_interpolation='linear between saved waveform vertices') for r in eh.rows if r['estimate_type']=='empirical']


def minimum_eye(rows):
    valid=[r for r in rows if r['EH'] is not None and np.isfinite(r['EH']) and r['status']=='available' and r['tail_support_status']=='supported']
    return min(valid,key=lambda r:(r['EH'],r['eye_id']))['eye_id'] if valid else None


def evaluate_phase(record,phase,center,settings,eyes=None):
    eyes=phase_eyes(record,phase,settings) if eyes is None else eyes
    row=next(r for r in eyes if r['eye_id']==center)
    values=dict(phase_ui=phase,center_eye_id=center,min_eye_id=minimum_eye(eyes),amplitude_lower=row['lower_boundary'],amplitude_upper=row['upper_boundary'],amplitude_midpoint=row['y_center'],EH=row['EH'],
        lower_sample_count=row['lower_sample_count'],upper_sample_count=row['upper_sample_count'],lower_N_alpha=row['lower_N_alpha'],upper_N_alpha=row['upper_N_alpha'],
        ell_ui=None,r_ui=None,EW_ui=None,left_eligible=None,right_eligible=None,left_accepted=None,right_accepted=None,left_exclusion_rate=None,right_exclusion_rate=None,left_N_alpha=None,right_N_alpha=None,
        candidate_phase_ui=None,midpoint_residual_ui=None,estimator='empirical',quantile_convention='NumPy linear / Hyndman-Fan type 7',amplitude_unit=record.snapshot.config.amplitude_unit,phase_unit='UI',population_quality='valid',status='valid',reason='')
    def fail(status,reason):values.update(status=status,population_quality=status,reason=reason);return values,eyes
    if row['EH'] is None or row['y_center'] is None:return fail('missing_valid_boundaries',row['status'])
    if row['EH']<=0:return fail('closed_center_eye','selected center eye has nonpositive signed EH; no replacement eye')
    if row['tail_support_status']!='supported':return fail('inadequate_tail_support','amplitude N*alpha below configured support threshold')
    # Manual-section EW otherwise consults an unrelated cached fixed-phase EH
    # closure. Fresh empirical closure above is authoritative for this pass.
    source=SimpleNamespace(run_id=record.run_id,data=record.data,snapshot=record.snapshot,eh_result=None)
    ew=analyze_width(source,EWSettings(eye_id=center,amplitude_source='manual',manual_amplitude=row['y_center'],reference_phase_ui=1.,alpha_left=settings.alpha_left,alpha_right=settings.alpha_right,
        min_accepted=settings.min_accepted,max_exclusion_rate=settings.max_exclusion_rate,min_tail_observations=settings.min_tail_observations))
    timing=next(r for r in ew.rows if r['estimate_type']=='empirical')
    values.update(ell_ui=timing['ell_ui'],r_ui=timing['r_ui'],EW_ui=timing['EW_full_ui'])
    for side in ('left','right'):
        for outcome in ('missing','ambiguous','invalid_support'):values[side+'_'+outcome]=timing.get(side+'_'+outcome,0)
    for key in ('left_eligible','right_eligible','left_accepted','right_accepted','left_exclusion_rate','right_exclusion_rate','left_N_alpha','right_N_alpha'):values[key]=timing[key]
    if any(timing[key] is None or timing[key]>settings.max_exclusion_rate for key in ('left_exclusion_rate','right_exclusion_rate')):return fail('unacceptable_crossing_exclusions',timing['population_quality'])
    if timing['ell_ui'] is None or timing['r_ui'] is None:return fail('missing_valid_boundaries',timing['status'])
    if timing['tail_support_status']!='supported':return fail('inadequate_tail_support','crossing N*alpha below configured support threshold')
    values['candidate_phase_ui']=(timing['ell_ui']+timing['r_ui'])/2
    values['midpoint_residual_ui']=values['candidate_phase_ui']-phase
    return values,eyes


def refine_shared_phase(record,settings=None,progress=lambda message:None):
    from .eye_timing import waveform_signature
    source_signature=waveform_signature(record) if record.data is not None and record.data.waveform is not None and hasattr(record.snapshot,"snapshot_json") else None
    settings=settings or SharedPhaseSettings();history=[];initial=[];final=[];changes=[];center=None;tol=None;last_phase=None
    def finish(status,reason):
        eye_rows=[]
        for stage,rows in [('initial',initial),('final' if status=='converged' else 'last_unconverged',final)]:
            for row in rows:eye_rows.append(dict(row,stage=stage,center_eye_id=center,is_center=row['eye_id']==center,is_minimum=row['eye_id']==minimum_eye(rows),refinement_status=status,phase_validity='converged' if stage=='final' else 'initial' if stage=='initial' else 'unconverged'))
        return SharedPhaseResult(settings,record.run_id,status,reason,center,minimum_eye(final),settings.initial_phase_ui,last_phase,max(0,len(history)-1),history[-1]['midpoint_residual_ui'] if history else None,tol,tuple(history),tuple(eye_rows),tuple(changes),source_signature)
    if record.data is None or record.data.waveform is None:return finish('waveform_unavailable','select a saved continuous waveform; independent finite lanes have no shared source clock')
    if not .5<=settings.initial_phase_ui<1.5:return finish('phase_outside_interval','allowed common-clock interval is [0.5,1.5) UI; no modulo wrapping')
    try:initial=phase_eyes(record,settings.initial_phase_ui,settings)
    except (ValueError,RuntimeError,FloatingPointError) as exc:return finish('missing_valid_boundaries',f'initial population evaluation failed: {exc}')
    final=initial;last_phase=settings.initial_phase_ui;center=minimum_eye(initial)
    if center is None:
        status='inadequate_tail_support' if any(r['EH'] is not None and r['tail_support_status']=='weak' for r in initial) else 'missing_valid_boundaries'
        return finish(status,'no supported valid signed EH available for center-eye selection')
    c=record.snapshot.config;tol=settings.amplitude_midpoint_tolerance*abs(c.levels[center+1]-c.levels[center])
    try:row,final=evaluate_phase(record,last_phase,center,settings,initial)
    except (ValueError,RuntimeError,FloatingPointError) as exc:return finish('missing_valid_boundaries',f'initial crossing evaluation failed: {exc}')
    row.update(iteration=0,phase_change_ui=None,amplitude_midpoint_change=None)
    history.append(row)
    if row['status']!='valid':return finish(row['status'],row['reason'])
    for iteration in range(1,settings.max_iterations+1):
        candidate=row['candidate_phase_ui']
        if not .5<=candidate<1.5:return finish('phase_outside_interval',f'candidate {candidate:g} UI is outside [0.5,1.5); last evaluated values are unconverged')
        progress(f'Shared phase iteration {iteration}: {candidate:.8f} UI; retained center eye {center}')
        try:new,eyes=evaluate_phase(record,candidate,center,settings)
        except (ValueError,RuntimeError,FloatingPointError) as exc:return finish('missing_valid_boundaries',f'candidate population evaluation failed at {candidate:g} UI: {exc}')
        new.update(iteration=iteration,phase_change_ui=candidate-last_phase,amplitude_midpoint_change=new['amplitude_midpoint']-row['amplitude_midpoint'] if new['amplitude_midpoint'] is not None else None)
        history.append(new);final=eyes;last_phase=candidate
        if new['min_eye_id']!=row['min_eye_id']:changes.append(dict(iteration=iteration,phase_ui=candidate,minimum_eye_id=new['min_eye_id'],retained_center_eye_id=center))
        if new['status']!='valid':return finish(new['status'],new['reason'])
        if abs(new['phase_change_ui'])<=settings.phase_tolerance_ui and abs(new['amplitude_midpoint_change'])<=tol and abs(new['midpoint_residual_ui'])<=settings.phase_tolerance_ui:
            return finish('converged','candidate amplitude and timing populations recomputed; phase, amplitude midpoint and final fixed-point residual meet tolerances')
        if len(history)>=3 and abs(candidate-history[-3]['phase_ui'])<=settings.phase_tolerance_ui and abs(new['amplitude_midpoint']-history[-3]['amplitude_midpoint'])<=tol and (abs(new['phase_change_ui'])>settings.phase_tolerance_ui or abs(new['amplitude_midpoint_change'])>tol):
            return finish('two_cycle','repeated two-cycle detected; undamped midpoint update retained')
        row=new
    return finish('iteration_limit','maximum midpoint updates reached; last-iterate results are unconverged')


def shared_phase_tables(result,settings=None):
    from .experiment_backend import TableData
    settings=settings or (result.settings if result else SharedPhaseSettings())
    metadata=dict(asdict(settings),estimator='empirical',quantile_convention='NumPy linear / Hyndman-Fan type 7',phase_unit='UI',amplitude_tolerance_unit='multiple of center-eye nominal adjacent spacing',allowed_phase_interval='[0.5,1.5) UI',status=result.status if result else 'not computed or stale')
    if result:metadata.update(amplitude_unit=result.iterations[0].get('amplitude_unit') if result.iterations else None,amplitude_tolerance_absolute_unit=result.iterations[0].get('amplitude_unit') if result.iterations else None,center_eye_id=result.center_eye_id,final_min_eye_id=result.final_min_eye_id,initial_phase_ui=result.initial_phase_ui,final_phase_ui=result.final_phase_ui,iteration_count=result.iteration_count,final_midpoint_residual_ui=result.final_midpoint_residual_ui,amplitude_tolerance_absolute=result.amplitude_tolerance_absolute,reason=result.reason)
    iterations=[dict(r,refinement_status=result.status) for r in result.iterations] if result else []
    return tuple(TableData.records(filename,sheet,rows,kind='shared-phase empirical refinement; saved waveform only') for filename,sheet,rows in [
        ('shared_phase_settings.csv','Shared_Phase_Settings',[metadata]),('shared_phase_iterations.csv','Shared_Phase_Iterations',iterations),('shared_phase_eyes.csv','Shared_Phase_Eyes',result.eyes if result else [])])
