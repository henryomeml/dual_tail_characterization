"""Experimental waveform timing stress and point/uniform validation models.

No GUI default, empirical estimator, pooled-fit parameter, or EW formula changes.
"""
import numpy as np
from scipy.optimize import brentq
from .ew_analytical import inverse_connector
from .lane_parameters import effective_parameters
from .shared_endpoints import assemble_shared_waveform
from .waveform import generate_waveform


def stress_assignments(clean_reference,eye=0):
    """Select inner two ordered classes on each edge from continuous timings."""
    assignments={};selection=[]
    for edge in ('left','right'):
        classes=[c for c in clean_reference['classes'] if c['eye_id']==eye and c['edge']==edge]
        if any(c['status']!='valid' for c in classes):raise ValueError('valid clean analytical classes required')
        ordered=sorted(classes,key=lambda c:c['analytical_time_ui'],reverse=edge=='left')
        for rank,(c,halfwidth) in enumerate(zip(ordered[:2],(.030,.015)),1):
            pair=(c['start_level_id'],c['end_level_id'])
            if pair in assignments and assignments[pair]!=halfwidth:raise ValueError('conflicting physical-event class stress')
            assignments[pair]=halfwidth
            selection.append(dict(eye_id=eye,edge=edge,rank_from_opening=rank,transition_class=c['transition_class'],halfwidth_ui=halfwidth,nominal_crossing_ui=c['analytical_time_ui']))
    return assignments,selection


def generate_stressed_waveform(snapshot,amplitude,assignments,seed,scale=1.,law="uniform"):
    """Use the actual shared-endpoint generator with a continuous time warp.

    The piecewise affine warp has anchors (0,0), (u0+delta,u0), (1,1).
    Therefore endpoints are preserved and the continuous crossing moves by
    delta. One draw is assigned per physical segment, independent of symbols.
    """
    if snapshot.mode!='shared_endpoints' or snapshot.to_dict().get('level_components'):
        raise ValueError('requires clean deterministic shared-endpoint configuration')
    c=snapshot.config
    if c.noise_std or c.channel_bandwidth_hz or any(c.endpoint_sigmas or []):raise ValueError('clean endpoints and no channel/sample noise required')
    if not np.isfinite(scale) or scale<0:raise ValueError('nonnegative finite stress scale required')
    if law not in ('uniform','beta22'):raise ValueError('law must be uniform or beta22')
    w=generate_waveform(c)
    lanes={(r['start'],r['end']):r for r in effective_parameters(snapshot)}
    source=np.full(c.n_symbols-1,.5);halfwidth=np.zeros(c.n_symbols-1)
    for pair,h in assignments.items():
        lane=lanes[pair]
        u=inverse_connector(amplitude,c.levels[pair[0]],c.levels[pair[1]],lane['kappa'],lane['center'])
        if not 0<u-scale*h<=u+scale*h<1:raise ValueError('full prescribed timing interval leaves valid segment')
        mask=(w.symbol_indices[:-1]==pair[0])&(w.symbol_indices[1:]==pair[1]);source[mask]=u;halfwidth[mask]=scale*h
    rng=np.random.default_rng(np.random.SeedSequence([int(seed),0x45575354]))
    standardized=rng.uniform(-1.,1.,c.n_symbols-1) if law=='uniform' else 2*rng.beta(2.,2.,c.n_symbols-1)-1
    perturbation=standardized*halfwidth
    if scale:
        # Non-stressed segments use the identity warp exactly.
        stressed=assemble_shared_waveform(c,w.symbol_indices,w.symbol_endpoint_values,w.endpoint_standard_normals,
                  lane_parameters=list(lanes.values()) if snapshot.to_dict().get('lane_overrides') else None,
                  transition_warp=(source,source+perturbation))
    else:stressed=w
    assert np.array_equal(stressed.final[::c.samples_per_ui],w.symbol_endpoint_values)
    stressed.metadata.update(experimental_timing_stress=dict(seed=seed,scale=scale,law=law,rule='one independent '+law+' draw per physical source segment; piecewise affine endpoint-preserving time warp',rng='SeedSequence([seed, 0x45575354]) independent of symbol stream'))
    return stressed,dict(nominal_phase_ui=source,perturbation_ui=perturbation,halfwidth_ui=halfwidth)


def probability(components,t,before=False):
    """Reference CDF for point/uniform/Beta(2,2); fits remain point/uniform."""
    x=np.asarray(t,dtype=float);answer=np.zeros_like(x)
    for c in components:
        if c['kind']=='point':value=x>c['low_ui'] if before else x>=c['low_ui']
        else:
            z=np.clip((x-c['low_ui'])/(c['high_ui']-c['low_ui']),0,1)
            if c['kind']=='uniform':value=z
            elif c['kind']=='beta22':value=3*z*z-2*z*z*z
            else:raise ValueError('unknown component kind')
        answer+=c['weight']*value
    return answer


def quantile(components,p):
    """Generalized inverse with explicit jump ownership and exact point masses."""
    if not 0<p<1 or not components or abs(sum(c['weight'] for c in components)-1)>1e-10:raise ValueError('valid probability and unit total weight required')
    knots=sorted({c[k] for c in components for k in ('low_ui','high_ui')})
    previous=knots[0]
    for t in knots:
        before=float(probability(components,t,before=True));at=float(probability(components,t))
        prior=float(probability(components,previous))
        if p<=prior:return float(previous)
        if p<=before and before>prior:
            if any(c['kind']=='beta22' for c in components):
                return float(brentq(lambda x:(before if x==t else float(probability(components,x)))-p,previous,t,xtol=1e-14))
            return float(previous+(t-previous)*(p-prior)/(before-prior))
        if p<=at:return float(t)
        previous=t
    if abs(float(probability(components,knots[-1]))-p)<1e-12:return float(knots[-1])
    raise ValueError('incomplete probability mass')


def reference_components(snapshot,events,amplitude,assignments,scale=1.,law="uniform"):
    """Prescribed law built from configured locations/spreads and accepted weights.

    This is called before fitting. With exclusions the unconditional law is
    deliberately unavailable until selection bias has been assessed.
    """
    if law not in ('uniform','beta22'):raise ValueError('law must be uniform or beta22')
    if any(e['acceptance_status']!='accepted' for e in events):raise ValueError('exclusions require acceptance-law assessment before using the unconditional reference')
    lanes={(r['start'],r['end']):r for r in effective_parameters(snapshot)};c=snapshot.config;components=[]
    for edge in ('left','right'):
        population=[e for e in events if e['side']==edge]
        for pair in sorted({(e['start_level_id'],e['end_level_id']) for e in population}):
            count=sum((e['start_level_id'],e['end_level_id'])==pair for e in population);lane=lanes[pair]
            u=inverse_connector(amplitude,c.levels[pair[0]],c.levels[pair[1]],lane['kappa'],lane['center'])
            h=scale*assignments.get(pair,0.)
            if not 0<u-h<=u+h<1:raise ValueError('reference interval outside valid crossing segment')
            t=u+(0 if edge=='left' else 1)
            components.append(dict(eye_id=0,edge=edge,transition_class=f'{pair[0]}->{pair[1]}',start_level_id=pair[0],end_level_id=pair[1],direction='rising' if pair[1]>pair[0] else 'falling',count=count,weight=count/len(population),
                kind=law if h else 'point',nominal_time_ui=t,halfwidth_ui=h,low_ui=t-h,high_ui=t+h,reference_origin='configured continuous connector and prescribed perturbation; observed accepted class weights'))
    return components


def fit_class_aware(events,stressed_pairs,point_tolerance_ui=2e-10):
    """Experimental labeled point/uniform MLE; no prescribed support inputs.

    Uniform endpoints are the sample extrema. Deterministic locations are the
    sample median, kept as exact atoms; the tolerance only checks clock-roundoff
    spread and is not a variance floor.
    """
    result=[]
    for edge in ('left','right'):
        population=[e for e in events if e['side']==edge and e['acceptance_status']=='accepted']
        for pair in sorted({(e['start_level_id'],e['end_level_id']) for e in population}):
            x=np.array([e['crossing_time_ui'] for e in population if (e['start_level_id'],e['end_level_id'])==pair])
            uniform=pair in stressed_pairs
            if not uniform and np.ptp(x)>point_tolerance_ui:raise ValueError('declared deterministic class has material spread')
            lo,hi=(float(x.min()),float(x.max())) if uniform else (float(np.median(x)),)*2
            if uniform and lo==hi:raise ValueError('uniform fit requires observed spread')
            result.append(dict(eye_id=0,edge=edge,transition_class=f'{pair[0]}->{pair[1]}',count=len(x),weight=len(x)/len(population),kind='uniform' if uniform else 'point',low_ui=lo,high_ui=hi,fit_origin='class-labeled samples only; uniform min/max MLE or exact median atom'))
    return result
