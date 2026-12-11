"""Fixed-amplitude dual-tail timing analysis of accepted saved-waveform crossings.

The common axis is clock boundary k-0.5 UI through k+1.5 UI, with the
central symbol center at 1 UI. No modulo wrapping or measured alignment.
"""
from dataclasses import dataclass,asdict,replace
import hashlib
import json
import numbers
import numpy as np
from .eye_height import EHSettings,fit_gaussian_mixture,mixture_tail_quantile,mixture_probability


@dataclass(frozen=True)
class EWSettings:
    eye_id: int=-1  # -1 means all eyes
    amplitude_source: str='eh'
    eh_estimator: str='fitted'
    manual_amplitude: float | None=None
    reference_phase_ui: float=1.
    alpha_left: float=.01
    alpha_right: float=.01
    left_components: int=1
    right_components: int=1
    variance_floor_ui2: float=1e-10
    fit_seed: int=123
    max_iterations: int=500
    fit_tolerance: float=1e-7
    min_accepted: int=20
    max_exclusion_rate: float=.01
    min_tail_observations: float=10.
    point_mass_tolerance_ui: float=1e-10
    diagnostic_closed_eh: bool=False
    crossing_rule: str='unique_half_open'

    def __post_init__(self):
        for key in ('eye_id','left_components','right_components','fit_seed','max_iterations','min_accepted'):
            value=getattr(self,key)
            if isinstance(value,bool) or not isinstance(value,numbers.Integral):raise ValueError(f'{key} must be an integer')
        if self.eye_id< -1 or min(self.left_components,self.right_components)<1 or max(self.left_components,self.right_components)>16 or self.min_accepted<2:raise ValueError('Invalid eye, component count or minimum accepted count')
        if self.amplitude_source not in ('eh','manual') or self.eh_estimator not in ('prescribed','empirical','fitted'):raise ValueError('Select eh/manual amplitude and an explicit EH estimator')
        for key in ('reference_phase_ui','alpha_left','alpha_right','variance_floor_ui2','fit_tolerance','max_exclusion_rate','min_tail_observations','point_mass_tolerance_ui'):
            value=getattr(self,key)
            if isinstance(value,bool) or not isinstance(value,numbers.Real) or not np.isfinite(value):raise ValueError(f'{key} must be finite')
        if self.manual_amplitude is not None and (isinstance(self.manual_amplitude,bool) or not np.isfinite(self.manual_amplitude)):raise ValueError('Manual amplitude must be finite')
        if self.amplitude_source=='manual' and self.manual_amplitude is None:raise ValueError('Manual amplitude is required')
        if not 0<self.alpha_left<.5 or not 0<self.alpha_right<.5 or not 0<=self.max_exclusion_rate<=1 or self.point_mass_tolerance_ui<0:raise ValueError('Invalid tail target, exclusion threshold or point-mass tolerance')
        if not isinstance(self.diagnostic_closed_eh,bool) or self.crossing_rule!='unique_half_open':raise ValueError('Only the recorded unique_half_open rule is supported')
        EHSettings(variance_floor=self.variance_floor_ui2,fit_seed=self.fit_seed,max_iterations=self.max_iterations,fit_tolerance=self.fit_tolerance,min_tail_observations=self.min_tail_observations)


def eh_signature(result):
    if result is None:return None
    return hashlib.sha256(json.dumps(dict(settings=asdict(result.settings),rows=result.rows),sort_keys=True,allow_nan=False).encode()).hexdigest()


def crossing_in_segment(times,values,amplitude):
    """One unique crossing in [start,end); exact vertices counted once.

    A pair of consecutive exact section samples is a plateau (ambiguous).
    Endpoints are owned by the next source segment, never counted twice.
    """
    times=np.asarray(times,dtype=float);values=np.asarray(values,dtype=float)
    if times.ndim!=1 or values.shape!=times.shape or len(times)<2 or not np.all(np.isfinite(times)) or not np.all(np.isfinite(values)) or not np.all(np.diff(times)>0) or not np.isfinite(amplitude):raise ValueError('Finite ordered segment samples and amplitude required')
    difference=values-amplitude;zero=difference==0
    if np.any(zero[:-1]&zero[1:]):return 'ambiguous','plateau at amplitude section',()
    roots=list(times[np.flatnonzero(zero)[:-1] if zero[-1] else np.flatnonzero(zero)])
    indices=np.flatnonzero((difference[:-1]<0)&(difference[1:]>0)|(difference[:-1]>0)&(difference[1:]<0))
    roots.extend(times[indices]+(times[indices+1]-times[indices])*(-difference[indices])/(difference[indices+1]-difference[indices]))
    roots=tuple(sorted(set(map(float,roots))))
    if len(roots)==1:return 'accepted','one unambiguous crossing',roots
    if len(roots)>1:return 'ambiguous','multiple crossings',roots
    return 'missing','end sample belongs to next segment' if zero[-1] else 'no crossing',roots


def saved_segment(w,start_ui,end_ui):
    """Clip saved sample vertices to a source clock interval, linear at ends."""
    c=w.config;origin=w.time[0]/c.symbol_period
    first=(start_ui-origin)*c.samples_per_ui;last=(end_ui-origin)*c.samples_per_ui
    if abs(first-round(first))<1e-8:first=float(round(first))
    if abs(last-round(last))<1e-8:last=float(round(last))
    if first< -1e-8 or last>len(w.final)-1+1e-8:raise ValueError('segment outside saved support')
    first=max(0.,first);last=min(float(len(w.final)-1),last)
    indices=np.unique(np.r_[first,np.arange(np.ceil(first),np.floor(last)+1),last])
    left=np.floor(indices).astype(int);right=np.minimum(left+1,len(w.final)-1);fraction=indices-left
    return origin+indices/c.samples_per_ui,(1-fraction)*w.final[left]+fraction*w.final[right]


@dataclass(frozen=True)
class EWResult:
    settings: EWSettings
    rows: tuple
    crossings: tuple=()
    event_status: tuple=()
    components: tuple=()
    validation: tuple=()
    eh_dependency: str | None=None


def measures(ell,r,reference,period):
    full=r-ell;center=(ell+r)/2;ml=reference-ell;mr=r-reference
    values=dict(ell=ell,r=r,EW_full=full,timing_center=center,margin_left=ml,margin_right=mr,EW_common=2*max(0.,min(ml,mr)),skew_from_reference=center-reference,t_ref=reference)
    return {f'{name}_{unit}':float(value*scale) for name,value in values.items() for unit,scale in (('ui',1.),('seconds',period),('ps',period*1e12))}


def analyze_crossing_populations(left,right,settings,*,run_id,eye_id,amplitude,period,references=None,counts=None,eh_status='unknown',reference_reason='no independently known waveform crossing distribution'):
    if not np.isfinite(period) or period<=0:raise ValueError('Symbol period must be finite and positive')
    populations=(np.asarray(left,dtype=float),np.asarray(right,dtype=float))
    if any(x.ndim!=1 or not np.all(np.isfinite(x)) for x in populations):raise ValueError('Crossing populations must be finite vectors')
    counts=counts or [dict(eligible=len(x),accepted=len(x),missing=0,ambiguous=0,invalid_support=0) for x in populations]
    fits={};components=[];quantiles={};validation=[]
    fit_settings=EHSettings(variance_floor=settings.variance_floor_ui2,fit_seed=settings.fit_seed,max_iterations=settings.max_iterations,fit_tolerance=settings.fit_tolerance,min_tail_observations=settings.min_tail_observations)
    for side,(x,alpha,k) in enumerate(zip(populations,(settings.alpha_left,settings.alpha_right),(settings.left_components,settings.right_components))):
        for kind in ('prescribed','empirical','fitted'):
            q=None;status='available';p=None;fit=None;residual=None
            try:
                if kind=='prescribed':
                    if references is None or references[side] is None:raise ValueError(reference_reason)
                    p=references[side]
                elif counts[side]['eligible']==0:raise ValueError('no eligible transitions')
                elif len(x)<settings.min_accepted:raise ValueError('insufficient accepted crossings')
                elif kind=='empirical':
                    q=float(np.quantile(x,1-alpha if side==0 else alpha,method='linear'))
                    status='empirical_point_mass' if np.ptp(x)<=settings.point_mass_tolerance_ui else 'available'
                else:
                    if np.ptp(x)<=settings.point_mass_tolerance_ui:raise ValueError('empirical point mass; no finite-sigma fit invented')
                    p,fit=fit_gaussian_mixture(x,k,fit_settings)
                if p is not None:
                    q=mixture_tail_quantile(p,alpha,upper=side==0)
                    residual=mixture_probability(p,q,survival=side==0)-alpha
                    for cid,(weight,mu,sigma) in enumerate(zip(p.weights,p.means,p.sigmas)):
                        components.append(dict(run_id=run_id,eye_id=eye_id,side='left' if side==0 else 'right',estimate_type=kind,component_id=cid,weight=weight,mean_ui=mu,sigma_ui=sigma,mean_seconds=mu*period,sigma_seconds=sigma*period,fit_status=fit['status'] if fit else 'prescribed',fit_diagnostics=fit,variance_floor_ui2=settings.variance_floor_ui2 if fit else None,variance_floor_seconds2=settings.variance_floor_ui2*period**2 if fit else None))
            except (ValueError,RuntimeError,FloatingPointError) as exc:status=f'unavailable: {exc}';q=None
            quantiles[side,kind]=(q,status,residual);fits[side,kind]=fit['status'] if fit else status
    exclusions=[(c['eligible']-c['accepted'])/c['eligible'] if c['eligible'] else None for c in counts]
    incomplete=any(rate is None or rate>settings.max_exclusion_rate for rate in exclusions)
    rows=[]
    ref_l,ref_r=quantiles[0,'prescribed'][0],quantiles[1,'prescribed'][0]
    for kind in ('prescribed','empirical','fitted'):
        ell,ls,lr=quantiles[0,kind];r,rs,rr=quantiles[1,kind]
        available=ell is not None and r is not None
        values=measures(ell,r,settings.reference_phase_ui,period) if available else {f'{name}_{unit}':None for name in ('ell','r','EW_full','timing_center','margin_left','margin_right','EW_common','skew_from_reference','t_ref') for unit in ('ui','seconds','ps')}
        for unit,scale in (('ui',1.),('seconds',period),('ps',period*1e12)):values['t_ref_'+unit]=settings.reference_phase_ui*scale
        comparable=ref_l is not None and ref_r is not None
        row=dict(run_id=run_id,eye_id=eye_id,amplitude_section=amplitude,amplitude_source=settings.amplitude_source,eh_estimator=settings.eh_estimator if settings.amplitude_source=='eh' else None,EH_closure_status=eh_status,diagnostic_closed_eh=settings.diagnostic_closed_eh,estimate_type=kind,
            alpha_left=settings.alpha_left,alpha_right=settings.alpha_right,symbol_period_seconds=period,**values,
            left_eligible=counts[0]['eligible'],right_eligible=counts[1]['eligible'],left_accepted=len(left),right_accepted=len(right),left_missing=counts[0]['missing'],right_missing=counts[1]['missing'],left_ambiguous=counts[0]['ambiguous'],right_ambiguous=counts[1]['ambiguous'],left_invalid_support=counts[0].get('invalid_support',0),right_invalid_support=counts[1].get('invalid_support',0),left_exclusion_rate=exclusions[0],right_exclusion_rate=exclusions[1],left_N_alpha=len(left)*settings.alpha_left,right_N_alpha=len(right)*settings.alpha_right,
            has_exclusions=any(rate is not None and rate>0 for rate in exclusions),tail_support_status='weak' if min(len(left)*settings.alpha_left,len(right)*settings.alpha_right)<settings.min_tail_observations else 'supported',
            population='conditional on transmitted-label eligible transitions with accepted unique crossings; observed occurrence weights; unpaired sides',population_quality='materially incomplete; not fully validated' if incomplete else 'within configured exclusion threshold',
            status=('conditional_incomplete' if incomplete else 'available') if available else f'left: {ls}; right: {rs}',timing_closure_status=('open' if r-ell>0 else 'closed') if available else 'unavailable',
            amplitude_open_claim=False if eh_status=='closed' else None,left_fit_status=fits[0,kind],right_fit_status=fits[1,kind],left_probability_residual=lr,right_probability_residual=rr,
            reference_validity='valid: independently prescribed crossing distributions' if comparable else f'unavailable: {reference_reason}',quantile_convention='NumPy linear / Hyndman-Fan type 7' if kind=='empirical' else 'full weighted mixture CDF / direct SF; residual checked')
        for metric,error in (('ell',ell-ref_l if comparable and ell is not None else None),('r',r-ref_r if comparable and r is not None else None),('EW_full',(r-ell)-(ref_r-ref_l) if comparable and available else None)):
            for unit,scale in (('ui',1.),('seconds',period),('ps',period*1e12)):row[f'{metric}_error_{unit}']=error*scale if error is not None else None
        rows.append(row)
        if comparable:validation.append(dict(row))
    return EWResult(settings,tuple(rows),components=tuple(components),validation=tuple(validation))


def analyze_width(record,settings=None,progress=lambda message:None,*,before_fit=None):
    """Extract and analyze saved crossings; optional observer runs before fitting.

    The experimental observer receives extracted event records/counts to build
    an independent configured reference. It must not mutate those records.
    Default extraction, fits and estimates follow the original code path.
    """
    adapter = getattr(record.snapshot, "import_adapter", None)
    if adapter is not None:
        return adapter.width(record, settings or EWSettings())
    settings=settings or EWSettings();data=record.data
    if data is None or data.waveform is None:raise ValueError('EW needs a saved continuous waveform; independent finite lanes have no preceding/following symbol edges')
    w=data.waveform;c=w.config;n=len(c.levels)
    centers=np.asarray(w.symbol_centers)/c.symbol_period if w.symbol_centers is not None else np.asarray(w.symbol_boundaries[:-1])/c.symbol_period+.5
    if len(centers)!=c.n_symbols:raise ValueError('Saved source clock must contain one center per retained symbol')
    if settings.eye_id>=n-1:raise ValueError('Eye selection outside alphabet')
    eyes=range(n-1) if settings.eye_id==-1 else (settings.eye_id,)
    all_rows=[];events=[];components=[];event_status=[]
    for eye in eyes:
        progress(f'Extracting saved crossings for eye {eye}')
        eh_row=next((r for r in record.eh_result.rows if r['eye_id']==eye and r['estimate_type']==settings.eh_estimator),None) if record.eh_result else None
        closure=eh_row['closure_status'] if eh_row else 'unknown'
        amplitude=settings.manual_amplitude if settings.amplitude_source=='manual' else eh_row['y_center'] if eh_row else None
        blocked='chosen EH midpoint unavailable; no estimator substitution' if amplitude is None else 'EH closed; enable explicit diagnostic crossing analysis' if closure=='closed' and not settings.diagnostic_closed_eh else None
        samples=[[],[]];counts=[dict(eligible=0,accepted=0,missing=0,ambiguous=0,invalid_support=0) for _ in range(2)]
        # A physical source segment can enter opposite-edge populations for
        # neighboring centers; extract it once, then project without wrapping.
        cache={};classes={}
        if blocked is None:
            for k in range(1,c.n_symbols-1):
                for side,segment in enumerate((k-1,k)):
                    a,b=map(int,w.symbol_indices[segment:segment+2])
                    if not (min(a,b)<=eye<max(a,b)):continue
                    counts[side]['eligible']+=1
                    start,end=map(float,centers[segment:segment+2]);clock_origin=float(centers[k]-1.)
                    if segment not in cache:
                        if start*c.symbol_period<w.valid_interval[0]-c.symbol_period*1e-9 or end*c.symbol_period>w.valid_interval[1]+c.symbol_period*1e-9:
                            cache[segment]=('invalid_support','segment crosses valid-data limits',())
                        else:
                            times,values=saved_segment(w,start,end)
                            cache[segment]=crossing_in_segment(times,values,amplitude)
                    status,reason,roots=cache[segment];counts[side][status]+=1
                    coordinate=float(roots[0]-clock_origin) if status=='accepted' else None
                    if coordinate is not None:samples[side].append(coordinate)
                    direction='rising' if b>a else 'falling';side_name='left' if side==0 else 'right';key=(side_name,f'{a}->{b}',direction)
                    group=classes.setdefault(key,dict(eligible=0,accepted=0,missing=0,ambiguous=0,invalid_support=0,_times=[]));group['eligible']+=1;group[status]+=1
                    if coordinate is not None:group['_times'].append(coordinate)
                    events.append(dict(run_id=record.run_id,eye_id=eye,central_symbol_id=k,source_segment_id=segment,side=side_name,start_level_id=a,end_level_id=b,transition_class=f'{a}->{b}',direction=direction,amplitude_section=amplitude,source_segment_start_ui=start,source_segment_end_ui=end,source_clock_origin_ui=clock_origin,source_segment_start_seconds=start*c.symbol_period,source_segment_end_seconds=end*c.symbol_period,source_crossing_ui=roots[0] if status=='accepted' else None,source_crossing_seconds=roots[0]*c.symbol_period if status=='accepted' else None,crossing_time_ui=coordinate,crossing_time_seconds=coordinate*c.symbol_period if coordinate is not None else None,crossing_offset_from_reference_ui=coordinate-settings.reference_phase_ui if coordinate is not None else None,acceptance_status=status,reason=reason,candidate_crossings_source_ui=roots))
        if before_fit is not None:
            before_fit(eye,amplitude,tuple(e for e in events if e['eye_id']==eye),counts)
        result=analyze_crossing_populations(*samples,settings,run_id=record.run_id,eye_id=eye,amplitude=amplitude,period=c.symbol_period,counts=counts,eh_status=closure)
        for row in result.rows:
            row['amplitude_unit']=c.amplitude_unit
            row['central_occurrences_considered']=max(0,c.n_symbols-2)
            if blocked:row['status']=f'unavailable: {blocked}'
        all_rows.extend(result.rows);components.extend(result.components)
        for (side,transition,direction),values in classes.items():
            times=values.pop('_times');alpha=settings.alpha_left if side=='left' else settings.alpha_right
            event_status.append(dict(run_id=record.run_id,eye_id=eye,side=side,transition_class=transition,direction=direction,**values,N_alpha=len(times)*alpha,empirical_inward_boundary_ui=float(np.quantile(times,1-alpha if side=='left' else alpha,method='linear')) if len(times)>=settings.min_accepted else None))
        for side,values in zip(('left','right'),counts):event_status.append(dict(run_id=record.run_id,eye_id=eye,side=side,transition_class='all',direction='pooled observed weights',**values,reason=blocked))
    return EWResult(settings,tuple(all_rows),tuple(events),tuple(event_status),tuple(components),eh_dependency=eh_signature(record.eh_result))


def crossing_classes(result):
    """Summarize existing eligible event records, without extracting or fitting."""
    groups={}
    for event in result.crossings:
        if 'start_level_id' not in event:continue  # direct distribution benchmarks have no transmitted labels
        a,b=event['start_level_id'],event['end_level_id']
        key=(event['eye_id'],event['side'],a,b,'rising' if b>a else 'falling')
        groups.setdefault(key,[]).append(event)
    rows=[]
    for (eye,edge,a,b,direction),events in sorted(groups.items()):
        accepted=[e['crossing_time_ui'] for e in events if e['acceptance_status']=='accepted']
        denominator=sum(e['acceptance_status']=='accepted' and e['eye_id']==eye and e['side']==edge for e in result.crossings)
        reasons={}
        for e in events:
            if e['acceptance_status']!='accepted':reasons[e['reason']]=reasons.get(e['reason'],0)+1
        rows.append(dict(run_id=events[0].get('run_id'),eye_id=eye,edge=edge,start_level_id=a,end_level_id=b,transition_class=f'{a}->{b}',direction=direction,
            eligible_count=len(events),accepted_count=len(accepted),excluded_count=len(events)-len(accepted),excluded_by_reason=json.dumps(reasons,sort_keys=True),
            missing_count=sum(e['acceptance_status']=='missing' for e in events),ambiguous_count=sum(e['acceptance_status']=='ambiguous' for e in events),invalid_support_count=sum(e['acceptance_status']=='invalid_support' for e in events),
            edge_accepted_count=denominator,accepted_share=len(accepted)/denominator if denominator else None,
            crossing_min_ui=float(min(accepted)) if accepted else None,crossing_median_ui=float(np.median(accepted)) if accepted else None,crossing_max_ui=float(max(accepted)) if accepted else None))
    return rows


def width_tables(result,settings=None):
    from .experiment_backend import TableData
    settings=settings or (result.settings if result else EWSettings())
    return tuple(TableData.records(filename,sheet,records,kind=kind) for filename,sheet,records,kind in (
        ('ew_settings.csv','EW_Settings',[dict(asdict(settings),analysis_status='computed' if result else 'not computed or stale')],'fixed-amplitude timing settings; UI fit variance floor'),
        ('ew_crossings.csv','EW_Crossings',result.crossings if result else [],'saved numerical source crossing events; never rendered pixels'),
        ('ew_event_status.csv','EW_Event_Status',result.event_status if result else [],'eligible/accepted/excluded by side, transition and direction'),
        ('ew_crossing_classes.csv','EW_Crossing_Classes',crossing_classes(result) if result else [],'ordered transmitted classes; shares use all accepted crossings of this eye and edge'),
        ('ew_components.csv','EW_Components',result.components if result else [],'full timing mixture parameters; fits performed in UI'),
        ('eye_width.csv','Eye_Width',result.rows if result else [],'signed full EW and symmetric width about fixed reference'),
        ('ew_validation.csv','EW_Validation',result.validation if result else [],'independently prescribed crossing-distribution references only')))
