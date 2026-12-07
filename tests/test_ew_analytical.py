import json
from dataclasses import replace
from types import SimpleNamespace
import numpy as np
import pytest
from matplotlib.figure import Figure
from dual_tail_characterization.lane_connector import connector
from dual_tail_characterization.ew_analytical import inverse_connector,discrete_boundary,analytical_reference
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.eye_width import EWResult,EWSettings,analyze_width
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings


@pytest.mark.parametrize('kappa',[1e-8,.7,10,70])
@pytest.mark.parametrize('center',[.2,.5,.73])
def test_inverse_generator_endpoint_normalization_and_midpoint(kappa,center):
    for start,end in [(0,3),(3,0)]:
        # Avoid loss of input phase information in floating-point saturated tails.
        phases=[center-.03,center,center+.03] if kappa==70 else [.01,.25,center,.75,.98]
        for phase in phases:
            amplitude=start+(end-start)*float(connector(phase,kappa,center))
            if 0<(amplitude-start)/(end-start)<1:
                assert inverse_connector(amplitude,start,end,kappa,center)==pytest.approx(phase,abs=3e-5 if kappa==70 else 2e-12)
    assert inverse_connector(1.5,0,3,kappa,center)==pytest.approx(center)


def test_discrete_inverse_shared_locations_and_interpolated_quantile_difference():
    rows=[dict(status='valid',analytical_time_ui=t,accepted_count=n,transition_class=label) for t,n,label in [(1,2,'a'),(1,1,'b'),(2,1,'c')]]
    result=discrete_boundary(rows,.75)
    assert result['reference_boundary_ui']==1
    assert result['cdf_before']==0 and result['cdf_at']==.75
    assert json.loads(result['contributing_classes'])==['a','b']
    assert discrete_boundary(rows,.76)['reference_boundary_ui']==2
    assert np.quantile([1,1,1,2],.75)==1.25  # keep empirical convention distinct
    with pytest.raises(ValueError):discrete_boundary([dict(rows[0],status='invalid')],.5)


def record(samples=32):
    raw=clear_preset(n=2).to_dict();raw['base'].update(n_symbols=64,samples_per_ui=samples,symbol_mode='explicit',sequence=[k%2 for k in range(64)])
    for row in raw['levels']:row['sigma']=0
    draft=LaneDraft(ExperimentConfig.parse(raw))
    for row in draft.rows:row['phase_shift']=.07 if row['start']==0 else -.04
    snapshot=draft.apply()
    r=RunRecord('test','t',snapshot,PlotSettings(),'','complete','test',data=generate_experiment(snapshot))
    result=analyze_width(r,EWSettings(amplitude_source='manual',manual_amplitude=.37,min_accepted=2))
    return r,result


def test_reference_sampling_convergence_clock_and_no_location_dependency():
    errors=[]
    for samples in [16,32,128]:
        r,result=record(samples);before=repr(result)
        ref=analytical_reference(r.snapshot,result)
        assert repr(result)==before
        assert all(c['status']=='valid' for c in ref['classes'])
        errors.append(max(abs(b['empirical_minus_reference_ui']) for b in ref['boundaries']))
        for c in ref['classes']:
            actual=[e['crossing_time_ui'] for e in result.crossings if e['side']==c['edge'] and e['start_level_id']==c['start_level_id']]
            assert max(abs(x-c['predicted_sampled_time_ui']) for x in actual)<1e-12
        # Location is independent of extracted crossing times, with weights held fixed.
        shifted=replace(result,crossings=tuple(dict(e,crossing_time_ui=e['crossing_time_ui']+.1) for e in result.crossings))
        assert [c['analytical_time_ui'] for c in analytical_reference(r.snapshot,shifted)['classes']]==[c['analytical_time_ui'] for c in ref['classes']]
    assert errors[-1]<errors[0]/10
    bad=replace(result,crossings=tuple(dict(e,source_segment_end_ui=e['source_segment_end_ui']+.01) for e in result.crossings))
    invalid=analytical_reference(r.snapshot,bad)
    assert all(c['status']=='invalid' for c in invalid['classes'])
    assert all(b['reference_boundary_ui'] is None for b in invalid['boundaries'])
    assert sum(c['accepted_count'] for c in invalid['classes'])==len(result.crossings)


def test_noisy_reference_is_explicitly_unavailable():
    r,result=record();raw=r.snapshot.to_dict()
    for row in raw['levels']:row['sigma']=.02
    raw.pop('lane_overrides',None)
    reference=analytical_reference(ExperimentConfig.parse(raw),result)
    assert all(c['status']=='invalid' for c in reference['classes'])
    assert all(b['reference_boundary_ui'] is None for b in reference['boundaries'])
