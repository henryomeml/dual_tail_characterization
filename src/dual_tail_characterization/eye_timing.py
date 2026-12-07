"""Fixed-amplitude geometry after shared-phase convergence; no new estimator."""
from dataclasses import dataclass, asdict
from types import SimpleNamespace
import hashlib
import json
import numpy as np
from .eye_width import EWSettings, analyze_width


def waveform_signature(record):
    """Bind analysis to numerical source and configured connector parameters."""
    digest=hashlib.sha256(record.snapshot.snapshot_json.encode())
    w=record.data.waveform
    for name in ('time','final','symbol_indices','symbol_endpoint_values','symbol_centers','symbol_boundaries','valid_interval'):
        a=getattr(w,name,None)
        if a is not None:
            a=np.asarray(a);digest.update(str((a.dtype,a.shape)).encode());digest.update(a.tobytes())
    return digest.hexdigest()


def phase_signature(result):
    return hashlib.sha256(json.dumps(asdict(result),sort_keys=True,allow_nan=False).encode()).hexdigest() if result else None


def geometry(ell,r,shared,period=None):
    """Signed diagnostics, including axes outside an otherwise open interval."""
    valid=all(v is not None and np.isfinite(v) for v in (ell,r,shared))
    values=dict(ell=ell,r=r,independent_center=(ell+r)/2 if valid else None,
        full_width=r-ell if valid else None,left_margin=shared-ell if valid else None,
        right_margin=r-shared if valid else None,
        signed_symmetric_width=2*min(shared-ell,r-shared) if valid else None,
        available_symmetric_width=max(0.,2*min(shared-ell,r-shared)) if valid else None,
        timing_offset=(ell+r)/2-shared if valid else None)
    out=dict(timing_open=bool(r>ell) if valid else None,
        shared_phase_inside_opening=bool(ell<shared<r) if valid else None)
    for name,value in values.items():
        for unit,factor in [('ui',1.),('seconds',period),('ps',period*1e12 if period is not None else None)]:
            out[name+'_'+unit]=float(value*factor) if value is not None and factor is not None else None
    return out


@dataclass(frozen=True)
class EyeTimingResult:
    run_id: str
    waveform_signature: str
    task1_signature: str
    task1_provenance: dict
    rows: tuple
    skew: tuple
    center_spread_ui: float | None
    center_spread_seconds: float | None
    center_spread_ps: float | None
    status: str


def compute_eye_timing(record,progress=lambda message:None):
    sp=getattr(record,'shared_phase_result',None)
    if sp is None or sp.status!='converged' or sp.settings!=record.shared_phase_settings or sp.run_id!=record.run_id:
        raise ValueError('Recompute a valid converged Task 1 result for this saved run first')
    signature=waveform_signature(record)
    if not sp.source_signature or sp.source_signature!=signature:
        raise ValueError('Task 1 waveform provenance missing or changed; recompute shared phase')
    final=[r for r in sp.eyes if r['stage']=='final']
    if sorted(r['eye_id'] for r in final)!=list(range(len(record.snapshot.config.levels)-1)):
        raise ValueError('Task 1 final eye boundaries incomplete')
    s=sp.settings;period=record.snapshot.config.symbol_period;rows=[]
    source=SimpleNamespace(run_id=record.run_id,data=record.data,snapshot=record.snapshot,eh_result=None)
    for eye in final:
        progress(f"Eye timing geometry: eye {eye['eye_id']} at fixed Task 1 amplitude")
        amplitude=eye['y_center'];closed=eye['EH'] is not None and eye['EH']<=0
        row=dict(run_id=record.run_id,eye_id=eye['eye_id'],decision_amplitude=amplitude,
            amplitude_unit=record.snapshot.config.amplitude_unit,shared_phase_ui=sp.final_phase_ui,
            amplitude_EH=eye['EH'],amplitude_closed=closed,diagnostic_only=closed,
            alpha_lower=s.alpha_lower,alpha_upper=s.alpha_upper,alpha_left=s.alpha_left,alpha_right=s.alpha_right,
            min_accepted=s.min_accepted,min_tail_observations=s.min_tail_observations,max_exclusion_rate=s.max_exclusion_rate,
            waveform_signature=signature,
            estimator='empirical',quantile_convention='NumPy linear / Hyndman-Fan type 7',
            task1_signature=phase_signature(sp),task1_center_eye_id=sp.center_eye_id,
            status='unavailable',reason='amplitude boundaries unavailable')
        ell=r=None
        if amplitude is not None and np.isfinite(amplitude):
            result=analyze_width(source,EWSettings(eye_id=eye['eye_id'],amplitude_source='manual',manual_amplitude=amplitude,
                reference_phase_ui=sp.final_phase_ui,alpha_left=s.alpha_left,alpha_right=s.alpha_right,
                min_accepted=s.min_accepted,min_tail_observations=s.min_tail_observations,max_exclusion_rate=s.max_exclusion_rate))
            timing=next(v for v in result.rows if v['estimate_type']=='empirical')
            for key,value in timing.items():
                if key.startswith(('left_','right_')) or key in ('tail_support_status','population_quality'):row[key]=value
            for edge in ('left','right'):
                row[edge+'_excluded']=timing[edge+'_eligible']-timing[edge+'_accepted']
                rate=timing[edge+'_exclusion_rate']
                row[edge+'_quality_status']=('insufficient accepted crossings' if timing[edge+'_accepted']<s.min_accepted else
                    'inadequate tail support' if timing[edge+'_N_alpha']<s.min_tail_observations else
                    'unacceptable exclusions' if rate is None or rate>s.max_exclusion_rate else 'valid')
            valid=(timing['ell_ui'] is not None and timing['r_ui'] is not None and timing['tail_support_status']=='supported'
                and eye['tail_support_status']=='supported'
                and all(timing[k] is not None and timing[k]<=s.max_exclusion_rate for k in ('left_exclusion_rate','right_exclusion_rate')))
            reason=timing['status'] if valid else '; '.join(
                [timing['status']]+[edge+': '+row[edge+'_quality_status'] for edge in ('left','right') if row[edge+'_quality_status']!='valid']+
                (['inadequate Task 1 amplitude tail support'] if eye['tail_support_status']!='supported' else []))
            row.update(status=('diagnostic_amplitude_closed' if closed else 'available') if valid else 'unavailable',reason=reason)
            # Retain reported boundaries even when quality disqualifies a center.
            ell,r=timing['ell_ui'],timing['r_ui']
            row.update(reported_ell_ui=ell,reported_r_ui=r)
            if not valid:ell=r=None
        row.update(geometry(ell,r,sp.final_phase_ui,period));rows.append(row)
    skew=[];centers=[r['independent_center_ui'] for r in rows]
    for a in rows:
        for b in rows:
            value=a['independent_center_ui']-b['independent_center_ui'] if a['independent_center_ui'] is not None and b['independent_center_ui'] is not None else None
            skew.append(dict(run_id=record.run_id,eye_i=a['eye_id'],eye_j=b['eye_id'],timing_offset_ui=value,
                timing_offset_seconds=value*period if value is not None else None,timing_offset_ps=value*period*1e12 if value is not None else None,
                kind='signed timing offset t_i - t_j; not statistical skewness'))
    spread=max(centers)-min(centers) if all(c is not None for c in centers) else None
    provenance=dict(settings=asdict(s),shared_phase_ui=sp.final_phase_ui,center_eye_id=sp.center_eye_id,
        fresh_midpoint_residual_ui=sp.final_midpoint_residual_ui,iteration_count=sp.iteration_count)
    return EyeTimingResult(record.run_id,signature,phase_signature(sp),provenance,tuple(rows),tuple(skew),spread,
        spread*period if spread is not None else None,spread*period*1e12 if spread is not None else None,
        'available' if spread is not None else 'incomplete: complete-device spread unavailable')


def current_eye_timing(record):
    result=getattr(record,'eye_timing_result',None)
    sp=getattr(record,'shared_phase_result',None)
    # Run data is immutable; signature is checked at calculation and export.
    return result if result and sp and sp.settings==record.shared_phase_settings and result.task1_signature==phase_signature(sp) and result.run_id==record.run_id else None


def timing_tables(result):
    from .experiment_backend import TableData
    skew=list(result.skew) if result else []
    if result:skew.append(dict(run_id=result.run_id,kind='complete-device center spread; not statistical skewness',center_spread_ui=result.center_spread_ui,center_spread_seconds=result.center_spread_seconds,center_spread_ps=result.center_spread_ps,status=result.status))
    return tuple(TableData.records(file,sheet,rows,kind='fixed Task 1 amplitudes; empirical timing geometry') for file,sheet,rows in [
        ('eye_timing_geometry.csv','Eye_Timing_Geometry',result.rows if result else []),('eye_timing_skew.csv','Eye_Timing_Skew',skew)])
