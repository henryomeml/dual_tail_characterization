"""Discrete deterministic connector timing reference; no extraction or fitting.

Locations use configured continuous connectors. Only observed accepted class
counts (never extracted crossing locations) determine the probability masses.
"""
import json
import numpy as np
from .lane_connector import connector, validate
from .lane_parameters import effective_parameters

LABEL='analytical timing reference with observed class weights'


def inverse_connector(amplitude, start, end, kappa, center=.5):
    """Invert the generator's normalized tanh and rational phase mapping."""
    validate(kappa,center)
    if not np.all(np.isfinite([amplitude,start,end])) or start==end:
        raise ValueError('finite distinct endpoints required for a unique crossing')
    h=(amplitude-start)/(end-start)
    if not 0<=h<1:
        raise ValueError('crossing outside the configured half-open segment [0,1)')
    if h==0:return 0.
    q=h if kappa<1e-6 else .5+2/kappa*np.arctanh((2*h-1)*np.tanh(kappa/4))
    u=q*center/((1-center)*(1-q)+q*center)
    if not 0<=u<1 or abs(float(start+(end-start)*connector(u,kappa,center))-amplitude)>1e-10*max(1,abs(start),abs(end)):
        raise ValueError('continuous inverse does not reproduce configured amplitude')
    return float(u)


def discrete_boundary(classes,p):
    """Q(p)=inf{t:F(t)>=p}; preserve classes sharing an identical location."""
    if not 0<p<1:raise ValueError('probability must lie in (0,1)')
    if not classes or any(c['status']!='valid' for c in classes):
        raise ValueError('incomplete/invalid classes; no weight renormalization')
    total=sum(c['accepted_count'] for c in classes)
    if not total:raise ValueError('no accepted class weights')
    locations={}
    for c in classes:locations.setdefault(c['analytical_time_ui'],[]).append(c)
    before=0
    for time,group in sorted(locations.items()):
        count=sum(c['accepted_count'] for c in group)
        if count and before+count>=p*total:
            return dict(reference_boundary_ui=time,cdf_before=before/total,cdf_at=(before+count)/total,
                        contributing_classes=json.dumps([c['transition_class'] for c in group if c['accepted_count']]))
        before+=count
    raise ValueError('probability mass incomplete')


def analytical_reference(snapshot,result):
    """Validate the deterministic shared-endpoint family, retaining invalid rows.

    This family has one configured kappa/center per ordered pair. Contextual,
    random-mixture, filtered and noisy models are explicitly unsupported here;
    they are never collapsed into a spurious one-location-per-pair reference.
    """
    from .eye_width import crossing_classes
    raw=snapshot.to_dict();c=snapshot.config
    reason=None
    if snapshot.mode!='shared_endpoints':reason='requires deterministic shared_endpoints; contextual/filtered models not collapsed'
    elif raw.get('level_components'):reason='mixture component/context references not implemented; no pair collapsing'
    elif c.noise_std or c.channel_bandwidth_hz or any(c.endpoint_sigmas or []):reason='channel/noisy endpoints have no deterministic connector reference'
    lanes={(r['start'],r['end']):r for r in effective_parameters(snapshot)}
    classes=[]
    for group in crossing_classes(result):
        eye,edge=group['eye_id'],group['edge'];a,b=group['start_level_id'],group['end_level_id'];lane=lanes[a,b]
        events=[e for e in result.crossings if e['eye_id']==eye and e['side']==edge and e['start_level_id']==a and e['end_level_id']==b]
        row=dict(group,reference_label=LABEL,analytical_time_ui=None,segment_phase_ui=None,kappa=lane['kappa'],center_ui=lane['center'],
                 amplitude_section=events[0]['amplitude_section'],endpoint_start=c.levels[a],endpoint_end=c.levels[b],weight=group['accepted_share'],status='valid',reason=None,
                 predicted_sampled_time_ui=None,predicted_interpolation_error_ui=None)
        try:
            if reason:raise ValueError(reason)
            if lane['mean_start']!=c.levels[a] or lane['mean_end']!=c.levels[b] or lane['sigma_start'] or lane['sigma_end']:
                raise ValueError('lane endpoints inconsistent with deterministic nominal endpoints')
            u=inverse_connector(row['amplitude_section'],c.levels[a],c.levels[b],lane['kappa'],lane['center'])
            # Shared generator: center(segment)=segment+.5; origin=center(k)-1.
            # The accepted source/clock metadata are checked, not used as fitted locations.
            offset=0 if edge=='left' else 1
            for e in events:
                if e['amplitude_section']!=row['amplitude_section']:
                    raise ValueError('amplitude section varies within ordered class; context split required')
                segment=e['source_segment_id'];k=e['central_symbol_id']
                expected_segment=k-1 if edge=='left' else k
                if segment!=expected_segment or not np.allclose([e['source_segment_start_ui'],e['source_segment_end_ui'],e['source_clock_origin_ui']],[segment+.5,segment+1.5,k-.5],rtol=0,atol=2e-9):
                    raise ValueError('event source segment/common clock disagrees with configured generator')
            row.update(analytical_time_ui=offset+u,segment_phase_ui=u)
            # Separate sampling-error check, never used as the reference location.
            lo=np.floor(u*c.samples_per_ui)/c.samples_per_ui;hi=min(1.,lo+1/c.samples_per_ui)
            y0=c.levels[a]+(c.levels[b]-c.levels[a])*float(connector(lo,lane['kappa'],lane['center']))
            y1=c.levels[a]+(c.levels[b]-c.levels[a])*float(connector(hi,lane['kappa'],lane['center']))
            predicted=offset+lo+(hi-lo)*(row['amplitude_section']-y0)/(y1-y0)
            row.update(predicted_sampled_time_ui=predicted,predicted_interpolation_error_ui=predicted-row['analytical_time_ui'])
        except ValueError as exc:row.update(status='invalid',reason=str(exc))
        classes.append(row)
    boundaries=[];widths=[]
    for eye in sorted({r['eye_id'] for r in result.rows}):
        estimates={r['estimate_type']:r for r in result.rows if r['eye_id']==eye}
        for edge,key,alpha,p in [('left','ell_ui',result.settings.alpha_left,1-result.settings.alpha_left),('right','r_ui',result.settings.alpha_right,result.settings.alpha_right)]:
            row=dict(eye_id=eye,edge=edge,reference_label=LABEL,alpha=alpha,quantile_probability=p,reference_boundary_ui=None,cdf_before=None,cdf_at=None,contributing_classes=None,
                     empirical_boundary_ui=estimates.get('empirical',{}).get(key),fitted_boundary_ui=estimates.get('fitted',{}).get(key),empirical_minus_reference_ui=None,fitted_minus_reference_ui=None,status='valid',reason=None,
                     empirical_quantile_convention='NumPy linear (Hyndman-Fan 7), unchanged',reference_quantile_convention='discrete inverse inf{t:F(t)>=p}')
            try:row.update(discrete_boundary([g for g in classes if g['eye_id']==eye and g['edge']==edge],p))
            except ValueError as exc:row.update(status='invalid',reason=str(exc))
            for kind in ['empirical','fitted']:
                if row[kind+'_boundary_ui'] is not None and row['reference_boundary_ui'] is not None:row[kind+'_minus_reference_ui']=row[kind+'_boundary_ui']-row['reference_boundary_ui']
            boundaries.append(row)
        left,right=boundaries[-2:]
        widths.append(dict(eye_id=eye,reference_EW_ui=right['reference_boundary_ui']-left['reference_boundary_ui'] if left['status']==right['status']=='valid' else None,
                           empirical_EW_ui=estimates.get('empirical',{}).get('EW_full_ui'),fitted_EW_ui=estimates.get('fitted',{}).get('EW_full_ui')))
    return dict(label=LABEL,classes=classes,boundaries=boundaries,widths=widths)


def analytical_tables(reference):
    from .experiment_backend import TableData
    return tuple(TableData.records(filename,sheet,reference[key],kind=LABEL) for filename,sheet,key in [
        ('ew_analytical_classes.csv','EW_Analytical_Classes','classes'),('ew_boundary_comparison.csv','EW_Boundary_Comparison','boundaries'),('ew_reference_widths.csv','EW_Reference_Widths','widths')])
