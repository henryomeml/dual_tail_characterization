"""Fixed-phase amplitude EH. No rendering data, EW, or error-rate conversion.

Empirical quantiles use NumPy's linear convention (Hyndman–Fan type 7).
Mixture upper boundaries solve SF(x)=alpha, never 1-CDF(x).
"""
from dataclasses import dataclass, asdict
import numbers
import numpy as np
from scipy.special import ndtr, logsumexp
from scipy.optimize import brentq
from .level_analysis import Components


@dataclass(frozen=True)
class EHSettings:
    phase_ui: float = .5  # after nominal symbol boundary, NOT display-relative
    alpha_lower: float = .01
    alpha_upper: float = .01
    conditioning: str = "symbol"  # independent lanes require explicit start/end
    component_counts: tuple = (1,)
    variance_floor: float = 1e-8  # amplitude_unit**2
    fit_seed: int = 123
    max_iterations: int = 500
    fit_tolerance: float = 1e-7  # mean log-likelihood improvement
    min_tail_observations: float = 10.

    def __post_init__(self):
        for name in ("phase_ui","alpha_lower","alpha_upper","variance_floor","fit_tolerance","min_tail_observations"):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,numbers.Real) or not np.isfinite(value):
                raise ValueError(f"{name} must be finite numeric")
        if not 0<=self.phase_ui<=1:raise ValueError("measurement phase must lie in [0,1] UI")
        if not 0<self.alpha_lower<.5 or not 0<self.alpha_upper<.5:raise ValueError("one-sided tail targets must lie in (0,0.5)")
        if self.variance_floor<=0 or self.fit_tolerance<=0 or self.min_tail_observations<1:raise ValueError("positive variance floor/tolerance and tail-support threshold >=1 required")
        if self.conditioning not in ("symbol","start","end"):raise ValueError("conditioning must be symbol, start or end")
        object.__setattr__(self,"component_counts",tuple(self.component_counts))
        if not self.component_counts or any(isinstance(k,bool) or not isinstance(k,numbers.Integral) or not 1<=k<=16 for k in self.component_counts):raise ValueError("explicit component counts must be integers in [1,16]")
        if isinstance(self.max_iterations,bool) or not isinstance(self.max_iterations,int) or self.max_iterations<1:raise ValueError("max_iterations must be a positive integer")
        if isinstance(self.fit_seed,bool) or not isinstance(self.fit_seed,int) or self.fit_seed<0:raise ValueError("fit_seed must be a nonnegative integer")


def mixture_probability(parameters,x,*,survival=False,left=False):
    """Full weighted CDF or SF, including prescribed deterministic atoms."""
    p=parameters
    w,mu,sd=map(np.asarray,(p.weights,p.means,p.sigmas))
    positive=sd>0
    probabilities=np.empty(len(w))
    z=(x-mu[positive])/sd[positive]
    probabilities[positive]=ndtr(-z if survival else z)
    probabilities[~positive]=(x<mu[~positive] if survival else x>=mu[~positive])
    if left:
        probabilities[~positive]=(x<=mu[~positive] if survival else x>mu[~positive])
    return float(np.dot(w,probabilities))


def mixture_tail_quantile(parameters,alpha,*,upper=False):
    """Generalized inverse, residual-checked; upper=True solves SF=alpha."""
    if not np.isfinite(alpha) or not 0<alpha<.5:raise ValueError("alpha must lie in (0,.5)")
    # Atoms have an interval of valid probability residuals, not an equality.
    for atom in sorted(set(mu for w,mu,sd in zip(parameters.weights,parameters.means,parameters.sigmas) if w>0 and sd==0)):
        below=mixture_probability(parameters,atom,survival=upper,left=True)
        at=mixture_probability(parameters,atom,survival=upper)
        if min(below,at)<=alpha<=max(below,at):return float(atom)
    weights=np.asarray(parameters.weights);active=weights>0
    means=np.asarray(parameters.means)[active];sigmas=np.asarray(parameters.sigmas)[active]
    span=max(float(np.ptp(means)),float(np.max(sigmas)),1.)
    lo=float(means.min()-span);hi=float(means.max()+span)
    def f(x):return mixture_probability(parameters,x,survival=upper)-alpha
    for _ in range(64):
        if f(lo)*f(hi)<=0:break
        span*=2;lo=float(means.min()-span);hi=float(means.max()+span)
    else:raise RuntimeError("mixture quantile bracket failed")
    x=float(brentq(f,lo,hi,xtol=1e-13,rtol=1e-14,maxiter=300))
    if abs(f(x))>max(1e-12,alpha*1e-7):raise RuntimeError("mixture quantile residual failed")
    return x


def fit_gaussian_mixture(samples,k,settings):
    """1D EM, data-only initialization, 3 reproducible starts, explicit K.

    Positive variance floor is absolute amplitude variance. Convergence uses
    mean observed log likelihood. Best converged start wins; failures are explicit.
    """
    x=np.asarray(samples,dtype=float)
    if x.ndim!=1 or not np.all(np.isfinite(x)) or len(x)<max(3,3*k):raise ValueError("insufficient finite samples for requested component count")
    if k<1 or int(k)!=k:raise ValueError("component count must be positive integer")
    if k==1:
        variance=max(float(np.var(x)),settings.variance_floor)
        return Components([1.],[float(x.mean())],[np.sqrt(variance)]),dict(status="converged",iterations=0,initialization="sample mean and MLE variance",variance_floor=settings.variance_floor)
    rng=np.random.default_rng(settings.fit_seed);best=None
    for start in range(3):
        mu=(np.quantile(x,(np.arange(k)+.5)/k) if start==0 else np.sort(rng.choice(x,k,replace=False)))
        var=np.full(k,max(float(np.var(x))/k,settings.variance_floor));weights=np.full(k,1/k);previous=None
        for iteration in range(1,settings.max_iterations+1):
            logs=np.log(weights)[None,:]-.5*(np.log(2*np.pi*var)[None,:]+(x[:,None]-mu)**2/var)
            normalizer=logsumexp(logs,axis=1);score=float(normalizer.mean())
            if previous is not None:
                if score<previous-1e-9:break
                if abs(score-previous)<=settings.fit_tolerance:
                    order=np.argsort(mu)
                    candidate=(score,Components(weights[order],mu[order],np.sqrt(var[order])),dict(status="converged",iterations=iteration,mean_log_likelihood=score,initialization="3 data-only starts: quantiles and seeded sample centers",variance_floor=settings.variance_floor,seed=settings.fit_seed))
                    if best is None or score>best[0]:best=candidate
                    break
            responsibilities=np.exp(logs-normalizer[:,None]);mass=responsibilities.sum(axis=0)
            if np.any(mass<1e-8):break
            weights=mass/len(x);mu=(responsibilities*x[:,None]).sum(axis=0)/mass
            var=np.maximum((responsibilities*(x[:,None]-mu)**2).sum(axis=0)/mass,settings.variance_floor)
            previous=score
    if best is None:raise RuntimeError("EM did not converge in any of 3 starts")
    return best[1],best[2]


@dataclass(frozen=True)
class EHResult:
    settings: EHSettings
    rows: tuple
    components: tuple
    populations: tuple


def analyze_populations(samples,references,settings,*,run_id,unit,reference_reason="known prescribed population",population="prescribed distribution draws",source_ids=None):
    """Same population, phase and targets for all three explicitly separate estimates."""
    n=len(samples)
    if len(references)!=n or len(settings.component_counts) not in (1,n):raise ValueError("one reference and sample vector per level; one K or K per level required")
    boundaries={};fit_info={};components=[];populations=[];solver_info={}
    for j,values in enumerate(samples):
        values=np.asarray(values,dtype=float)
        if values.ndim!=1 or not np.all(np.isfinite(values)):raise ValueError("conditioned samples must be finite vectors")
        populations.append(dict(level_id=j,sample_count=len(values),source_observation_ids=list(map(int,source_ids[j])) if source_ids is not None else None))
        for kind in ("prescribed","empirical","fitted"):
            p=None;status="available";lo=hi=None
            try:
                if kind=="empirical":
                    if not len(values):raise ValueError("absent level")
                    lo=float(np.quantile(values,settings.alpha_upper,method="linear"))
                    hi=float(np.quantile(values,1-settings.alpha_lower,method="linear"))
                else:
                    if kind=="prescribed":
                        p=references[j]
                        if p is None:raise ValueError('absent level; no prescribed conditional population' if not len(values) else reference_reason)
                    else:
                        k=settings.component_counts[j if len(settings.component_counts)>1 else 0]
                        p,fit_info[j]=fit_gaussian_mixture(values,k,settings)
                    lo=mixture_tail_quantile(p,settings.alpha_upper)
                    hi=mixture_tail_quantile(p,settings.alpha_lower,upper=True)
                    solver_info[j,kind]=(mixture_probability(p,lo)-settings.alpha_upper,mixture_probability(p,hi,survival=True)-settings.alpha_lower)
                if p is not None:
                    for k,(w,mu,sd) in enumerate(zip(p.weights,p.means,p.sigmas)):
                        components.append(dict(run_id=run_id,level_id=j,estimate_type=kind,component_id=k,weight=w,mean=mu,sigma=sd,amplitude_unit=unit,measurement_phase_ui=settings.phase_ui,
                            fit_status=fit_info.get(j,{}).get('status') if kind=='fitted' else None,
                            fit_iterations=fit_info.get(j,{}).get('iterations') if kind=='fitted' else None,
                            fit_initialization=fit_info.get(j,{}).get('initialization') if kind=='fitted' else None,
                            fit_mean_log_likelihood=fit_info.get(j,{}).get('mean_log_likelihood') if kind=='fitted' else None,
                            fit_variance_floor=settings.variance_floor if kind=='fitted' else None))
            except (ValueError,RuntimeError,FloatingPointError) as exc:
                status=f"unavailable: {exc}";lo=hi=None
                if kind=="fitted":fit_info[j]=dict(status=status)
            boundaries[j,kind]=(lo,hi,status)
    rows=[]
    for i in range(n-1):
        for kind in ("prescribed","empirical","fitted"):
            _,lower,ls=boundaries[i,kind];upper,_,us=boundaries[i+1,kind]
            available=lower is not None and upper is not None
            eh=upper-lower if available else None
            ref_lower=boundaries[i,"prescribed"][1];ref_upper=boundaries[i+1,"prescribed"][0]
            comparable=ref_lower is not None and ref_upper is not None
            nl,nu=len(samples[i]),len(samples[i+1])
            rows.append(dict(run_id=run_id,eye_id=i,lower_level_id=i,upper_level_id=i+1,measurement_phase_ui=settings.phase_ui,
                displayed_coordinate_2ui_zero_offset=(1+settings.phase_ui-.5 if settings.conditioning=="symbol" else None),conditioning=settings.conditioning,population=population,
                amplitude_unit=unit,alpha_lower=settings.alpha_lower,alpha_upper=settings.alpha_upper,lower_sample_count=nl,upper_sample_count=nu,
                lower_N_alpha=nl*settings.alpha_lower,upper_N_alpha=nu*settings.alpha_upper,
                lower_boundary=lower,upper_boundary=upper,EH=eh,y_center=(lower+upper)/2 if available else None,estimate_type=kind,
                lower_boundary_error=lower-ref_lower if comparable and lower is not None else None,
                upper_boundary_error=upper-ref_upper if comparable and upper is not None else None,
                EH_error=eh-(ref_upper-ref_lower) if comparable and available else None,
                closure_status=("open" if eh>0 else "closed") if available else "unavailable",
                status="available" if available else f"lower: {ls}; upper: {us}",
                tail_support_status="weak" if min(nl*settings.alpha_lower,nu*settings.alpha_upper)<settings.min_tail_observations else "supported",
                lower_tail_support="weak" if nl*settings.alpha_lower<settings.min_tail_observations else "supported",
                upper_tail_support="weak" if nu*settings.alpha_upper<settings.min_tail_observations else "supported",
                quantile_convention="NumPy linear / Hyndman-Fan type 7" if kind=="empirical" else "full weighted CDF lower tail; direct SF upper tail; residual checked",
                lower_fit_status=fit_info.get(i,{}).get("status") if kind=="fitted" else None,
                upper_fit_status=fit_info.get(i+1,{}).get("status") if kind=="fitted" else None,
                lower_solver_probability_residual=solver_info.get((i,kind),(None,None))[1],
                upper_solver_probability_residual=solver_info.get((i+1,kind),(None,None))[0],
                solver_status=('validated generalized inverse: continuous residual or atom probability interval' if available else 'unavailable; see boundary status') if kind!='empirical' else 'not applicable: empirical linear quantile',
                reference_validity="valid: same population and phase" if comparable else f"unavailable: {reference_reason}"))
    return EHResult(settings,tuple(rows),tuple(components),tuple(populations))


def analyze_run(record,settings=None):
    """Extract one linear-interpolated saved amplitude per eligible labeled symbol."""
    adapter = getattr(record.snapshot, "import_adapter", None)
    if adapter is not None:
        return adapter.amplitude(record, settings or EHSettings())
    settings=settings or EHSettings()
    data=record.data;c=record.snapshot.config;n=len(c.levels);arrays=data.arrays
    references=[None]*n;reason="no independently known post-channel/phase distribution"
    w=data.waveform
    if w is None:
        if settings.conditioning not in ("start","end"):
            raise ValueError("Independent lanes require explicit phase and start/end conditioning")
        from .experiment_backend import phase_samples
        values=phase_samples(arrays["segments"],settings.phase_ui)
        labels=arrays["segment_labels"][:,0 if settings.conditioning=="start" else 1]
        ids=np.arange(len(values));population=f"independent realizations; {settings.conditioning}-level labels, segment u={settings.phase_ui:g}; not a continuous waveform"
        # Conditional mixture uses actual observed lane occurrence weights.
        from .lane_parameters import effective_parameters
        from .lane_connector import connector
        lookup={(r['start'],r['end']):r for r in effective_parameters(record.snapshot)}
        raw=record.snapshot.to_dict();u=settings.phase_ui;x=u*c.samples_per_ui;f=x-np.floor(x);factor=(1-f)**2+f**2
        for j in range(n):
            pairs,counts=np.unique(arrays['segment_labels'][labels==j],axis=0,return_counts=True)
            if not len(counts):continue
            mus=[];sds=[]
            for a,b in pairs:
                r=lookup[int(a),int(b)];grid=np.arange(c.samples_per_ui+1)/c.samples_per_ui
                weights=connector(grid,r['kappa'],r['center'])
                h=float(np.interp(u,grid,weights))
                mus.append((1-h)*r['mean_start']+h*r['mean_end'])
                vertex_sigmas=(1-weights)*r['sigma_start']+weights*r['sigma_end']
                if raw['noise_model']=='trace_offset':
                    variance=((1-h)*r['sigma_start']+h*r['sigma_end'])**2
                else:
                    variance=(1-f)**2*vertex_sigmas[int(np.floor(x))]**2+f**2*vertex_sigmas[int(np.ceil(x))]**2
                variance+=c.noise_std**2*factor
                sds.append(np.sqrt(variance))
            references[j]=Components(counts/counts.sum(),mus,sds)
        reason="conditional observed lane weights; prescribed phase-local Gaussian components including interpolation noise variance"
    else:
        if settings.conditioning!="symbol":raise ValueError("continuous waveform requires transmitted symbol conditioning")
        if settings.phase_ui==1:raise ValueError("continuous phase uses [0,1); 1 UI belongs to the next symbol")
        times=(np.arange(c.n_symbols)+settings.phase_ui)*c.symbol_period
        valid=(times>=w.valid_interval[0])&(times<=w.valid_interval[1])&(times>=w.time[0])&(times<=w.time[-1])
        ids=np.flatnonzero(valid);values=np.interp(times[valid],w.time,w.final);labels=w.symbol_indices[valid]
        population="retained transmitted-symbol labels; one saved-waveform linear-interpolated observation per valid symbol; guards excluded"
        if record.snapshot.mode in ("shared_endpoints","history_endpoints") and settings.phase_ui==.5 and c.channel_bandwidth_hz is None and c.noise_std==0 and w.symbol_endpoint_values is not None and np.array_equal(w.final,w.noiseless) and np.allclose(values,w.symbol_endpoint_values[ids],rtol=0,atol=1e-12):
            for j in range(n):
                selected=ids[labels==j]
                if len(selected):
                    pairs=np.column_stack((arrays['endpoint_means'][selected],arrays['endpoint_sigmas'][selected]))
                    unique,counts=np.unique(pairs,axis=0,return_counts=True)
                    references[j]=Components(counts/counts.sum(),unique[:,0],unique[:,1])
            reason="known unmodified symbol-center endpoint distributions; actual observed context weights"
            if record.snapshot.to_dict().get('level_components'):
                from .endpoint_mixtures import distributions
                references=distributions(record.snapshot)
                reason='configured full weighted endpoint mixture at symbol center; no filtering/sample noise; component labels not used for fitting'
    samples=[values[labels==j] for j in range(n)]
    return analyze_populations(samples,references,settings,run_id=record.run_id,unit=c.amplitude_unit,reference_reason=reason,population=population,source_ids=[ids[labels==j] for j in range(n)])


def result_tables(result):
    from .experiment_backend import TableData
    return (TableData.records("eye_height.csv","Eye_Height",result.rows,kind="fixed-phase per-eye amplitude EH; no BER/SER conversion"),
            TableData.records("eye_height_components.csv","EH_Components",result.components,kind="prescribed and independently fitted parameters"),
            TableData.records("eye_height_settings.csv","EH_Settings",[asdict(result.settings)],kind="measurement settings; independent of display"))
