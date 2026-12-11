"""Independent finite-population continuous-connector reference for validation.

Does not import shared_phase, its evaluator, saved-sample interpolation, EH/EW
extractors, or their quantile wrappers. Endpoint realizations/labels are known
simulator inputs; no sampled waveform amplitude or extracted crossing is used.
"""
import numpy as np
from dual_tail_characterization.lane_parameters import effective_parameters


def weights(u,kappa,center):
    q=u*(1-center)/(center*(1-u)+u*(1-center))
    return .5*(1+np.tanh(kappa*(q-.5)/2)/np.tanh(kappa/4))


def parameters(snapshot):
    rows=effective_parameters(snapshot)
    return {(r['start'],r['end']):(r['kappa'],r['center']) for r in rows}


def amplitude_rows(w,snapshot,t,alpha=.01):
    n=len(w.symbol_indices);times=np.arange(n,dtype=float)+t-.5
    valid=(times>=.5)&(times<=n-.5)
    ids=np.flatnonzero(valid);time=times[valid]
    segments=np.minimum(np.floor(time-.5).astype(int),n-2);u=time-(segments+.5)
    pairs=np.stack((w.symbol_indices[segments],w.symbol_indices[segments+1]),axis=1)
    lookup=parameters(snapshot);k=np.array([lookup[tuple(p)][0] for p in pairs]);center=np.array([lookup[tuple(p)][1] for p in pairs])
    h=weights(u,k,center);v=w.symbol_endpoint_values[segments]+h*(w.symbol_endpoint_values[segments+1]-w.symbol_endpoint_values[segments])
    samples=[v[w.symbol_indices[ids]==j] for j in range(len(snapshot.config.levels))]
    rows=[]
    for eye in range(len(samples)-1):
        lower=float(np.quantile(samples[eye],1-alpha,method='linear'));upper=float(np.quantile(samples[eye+1],alpha,method='linear'))
        rows.append(dict(eye_id=eye,lower_boundary=lower,upper_boundary=upper,EH=upper-lower,y_center=(upper+lower)/2,lower_sample_count=len(samples[eye]),upper_sample_count=len(samples[eye+1])))
    return rows


def crossings(w,snapshot,eye,amplitude):
    ids=w.symbol_indices;endpoints=w.symbol_endpoint_values;lookup=parameters(snapshot)
    a,b=ids[:-1],ids[1:];eligible=(np.minimum(a,b)<=eye)&(np.maximum(a,b)>eye)
    segments=np.flatnonzero(eligible);pairs=np.stack((a[eligible],b[eligible]),axis=1)
    k=np.array([lookup[tuple(p)][0] for p in pairs]);center=np.array([lookup[tuple(p)][1] for p in pairs])
    h=(amplitude-endpoints[segments])/(endpoints[segments+1]-endpoints[segments])
    valid=(h>=0)&(h<1)
    if not np.all(valid):raise ValueError('reference eligible class endpoints do not straddle amplitude')
    q=.5+2/k*np.arctanh((2*h-1)*np.tanh(k/4));u=q*center/((1-center)*(1-q)+q*center)
    left=u[segments<len(ids)-2];right=1+u[segments>=1]
    return left,right


def evaluate(w,snapshot,phase,center,alpha=.01):
    eyes=amplitude_rows(w,snapshot,phase,alpha);row=eyes[center]
    left,right=crossings(w,snapshot,center,row['y_center'])
    ell=float(np.quantile(left,1-alpha,method='linear'));r=float(np.quantile(right,alpha,method='linear'))
    return dict(phase_ui=phase,amplitude_lower=row['lower_boundary'],amplitude_upper=row['upper_boundary'],amplitude_midpoint=row['y_center'],EH=row['EH'],ell_ui=ell,r_ui=r,candidate_phase_ui=(ell+r)/2,midpoint_residual_ui=(ell+r)/2-phase),eyes


def solve(w,snapshot,initial=1.,alpha=.01):
    rows=amplitude_rows(w,snapshot,initial,alpha);center=min(rows,key=lambda r:(r['EH'],r['eye_id']))['eye_id'];phase=initial;history=[]
    for _ in range(80):
        row,eyes=evaluate(w,snapshot,phase,center,alpha);history.append(row)
        candidate=row['candidate_phase_ui']
        if abs(candidate-phase)<1e-11:return dict(center_eye_id=center,phase_ui=phase,rows=eyes,history=history,residual_ui=row['midpoint_residual_ui'])
        phase=candidate
        if not .5<=phase<1.5:raise ValueError('reference phase outside valid symbol interval')
    raise RuntimeError('independent continuous reference did not converge')
