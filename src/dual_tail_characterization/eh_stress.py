"""Ready-to-run electrical-amplitude EH stress definitions, not timing jitter."""
from .experiment_config import clear_preset,ExperimentConfig
from .eye_height import EHSettings

PRESETS={
 'EH Baseline':'Single Gaussian per level, sigma 0.10 V.',
 'EH High RJ Small Opening':'Top-level sigma 0.30 V; small positive top EH at the configured 1% tails.',
 'EH High RJ Closed':'Top-level sigma 0.35 V; negative top EH is retained and marked closed.',
 'EH High DJ Bottom Split':'Bottom components at -0.50/+0.50 V, weights 0.5/0.5, each sigma 0.10 V.',
 'EH Combined Small Openings':'Bottom split as above plus top-level sigma 0.30 V.',
}
SEEDS=(123,456,789,1011,2027)


def stress_preset(name,*,seed=123,n_symbols=160000,samples_per_ui=16):
    if name not in PRESETS:raise ValueError('Unknown EH stress preset')
    raw=clear_preset().to_dict()
    raw['preset_name']=raw['stress_preset']=name;raw['output_root']='runs/eh_stress_gui'
    raw['base'].update(n_symbols=n_symbols,samples_per_ui=samples_per_ui,seed=seed,amplitude_unit='V',channel_bandwidth_hz=None,noise_std=0.,shared_kappa=10.,display_phase_ui=0.)
    for r in raw['levels']:r.update(mean=float(r['level_id']),sigma=.1,probability=.25)
    top=.35 if name=='EH High RJ Closed' else .30 if name in ('EH High RJ Small Opening','EH Combined Small Openings') else .1
    raw['levels'][3]['sigma']=top
    rows=[]
    for j in range(4):
        split=j==0 and name in ('EH High DJ Bottom Split','EH Combined Small Openings')
        for k,mu in enumerate((-.5,.5) if split else (float(j),)):
            rows.append(dict(level_id=j,component_id=k,weight=.5 if split else 1.,mean=mu,sigma=top if j==3 else .1))
    raw['level_components']=rows
    return ExperimentConfig.parse(raw)


def stress_settings(snapshot):
    from .endpoint_mixtures import grouped
    return EHSettings(phase_ui=.5,alpha_lower=.01,alpha_upper=.01,component_counts=tuple(len(g) for g in grouped(snapshot)))
