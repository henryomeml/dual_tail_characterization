"""Prescribed per-level endpoint mixtures; component labels never classify levels."""
import numpy as np
from .level_analysis import Components


def validate_components(rows,levels):
    from .experiment_config import number
    result=[];seen=set()
    for i,row in enumerate(rows):
        if set(row)!={'level_id','component_id','weight','mean','sigma'}:
            raise ValueError(f'Level component row {i+1}: level_id, component_id, weight, mean, sigma required')
        j=number(row['level_id'],'component level ID',True)
        k=number(row['component_id'],'component ID',True)
        if not 0<=j<len(levels) or k<0 or (j,k) in seen:raise ValueError('Invalid or duplicate level/component identifier')
        seen.add((j,k))
        result.append(dict(level_id=j,component_id=k,**{name:number(row[name],f'component {j}/{k} {name}') for name in ('weight','mean','sigma')}))
    for j in range(len(levels)):
        group=[r for r in result if r['level_id']==j]
        if not group:raise ValueError(f'Level {j} requires at least one component')
        Components([r['weight'] for r in group],[r['mean'] for r in group],[r['sigma'] for r in group])
    return sorted(result,key=lambda r:(r['level_id'],r['component_id']))


def grouped(snapshot):
    raw=snapshot.to_dict()
    rows=raw.get('level_components') or [dict(level_id=r['level_id'],component_id=0,weight=1.,mean=r['mean'],sigma=r['sigma']) for r in raw['levels']]
    return [[r for r in rows if r['level_id']==j] for j in range(len(raw['levels']))]


def distributions(snapshot):
    return [Components([r['weight'] for r in group],[r['mean'] for r in group],[r['sigma'] for r in group]) for group in grouped(snapshot)]


def component_summary(snapshot):
    return '; '.join(f"L{j}: μ="+'/'.join(f"{r['mean']:g}" for r in group)+' σ='+'/'.join(f"{r['sigma']:g}" for r in group) for j,group in enumerate(grouped(snapshot)))


def generate_endpoint_mixture(snapshot,base_waveform):
    """Retain legacy symbol/Z streams; independent categorical stream selects K.

    Draw all uniforms even for K=1, so case changes preserve the other levels.
    One endpoint is realized per symbol and reused by the existing assembler.
    """
    from .shared_endpoints import assemble_shared_waveform
    c=base_waveform.config
    rng=np.random.default_rng(np.random.SeedSequence(c.seed).spawn(4)[3])
    uniforms=rng.random(c.n_symbols);means=np.empty(c.n_symbols);sigmas=means.copy();ids=np.empty(c.n_symbols,dtype=int)
    for j,group in enumerate(grouped(snapshot)):
        mask=base_waveform.symbol_indices==j
        cumulative=np.cumsum([r['weight'] for r in group]);cumulative[-1]=1.
        chosen=np.searchsorted(cumulative,uniforms[mask],side='right')
        ids[mask]=np.asarray([r['component_id'] for r in group])[chosen]
        means[mask]=np.asarray([r['mean'] for r in group])[chosen]
        sigmas[mask]=np.asarray([r['sigma'] for r in group])[chosen]
    endpoints=means+sigmas*base_waveform.endpoint_standard_normals
    metadata=dict(level_components=snapshot.to_dict()['level_components'],
        component_assignment='independent categorical labels; between-component statistical structure, not proof of deterministic physical noise',
        component_rng='SeedSequence(seed).spawn(4)[3]; one uniform/symbol; legacy endpoint Z stream retained',
        stress_preset=snapshot.to_dict().get('stress_preset'),reference_population='configured full weighted endpoint mixtures at symbol centers only')
    w=assemble_shared_waveform(c,base_waveform.symbol_indices,endpoints,base_waveform.endpoint_standard_normals,metadata_extra=metadata,lane_parameters=snapshot.to_dict().get('lane_overrides'))
    return w,dict(endpoint_component_ids=ids,endpoint_component_uniforms=uniforms,endpoint_means=means,endpoint_sigmas=sigmas)
