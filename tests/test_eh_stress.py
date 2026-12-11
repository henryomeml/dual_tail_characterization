from dataclasses import replace
import numpy as np
import pytest
from scipy.stats import norm
from matplotlib.figure import Figure
from dual_tail_characterization.eh_stress import PRESETS,stress_preset,stress_settings
from dual_tail_characterization.endpoint_mixtures import distributions
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.eye_height import analyze_run,mixture_tail_quantile
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run
from dual_tail_characterization.run_controller import RunRecord,RunController


def record(name):
    s=stress_preset(name,n_symbols=4096)
    return RunRecord(name,'t',s,PlotSettings(time_bins_per_ui=16,max_traces=10),'runs/stress-test','complete','test',data=generate_experiment(s),eh_settings=stress_settings(s))


def test_prescribed_stress_references_and_middle_boundaries():
    middle=[]
    expected=[.534730425,.069460850,-.046856543,.534730425,.069460850]
    for name,top in zip(PRESETS,expected):
        r=record(name);result=analyze_run(r,r.eh_settings)
        rows=[row for row in result.rows if row['estimate_type']=='prescribed']
        middle.append((rows[1]['lower_boundary'],rows[1]['upper_boundary'],rows[1]['EH']))
        assert rows[2]['EH']==pytest.approx(top,abs=1e-8)
        assert rows[2]['EH']==pytest.approx(1-norm.isf(.01)*(.1+distributions(r.snapshot)[3].sigmas[0]),abs=1e-12)
        if 'Split' in name or 'Combined' in name:
            assert rows[0]['EH']==pytest.approx(.06199032153,abs=1e-10)
            assert rows[0]['lower_boundary']==mixture_tail_quantile(distributions(r.snapshot)[0],.01,upper=True)
        if name=='EH High RJ Closed':assert rows[2]['EH']<0 and rows[2]['closure_status']=='closed'
    assert all(value==middle[0] for value in middle)


def test_shared_endpoints_component_ids_and_matched_populations():
    baseline=record('EH Baseline');split=record('EH High DJ Bottom Split');w=split.data.waveform;c=w.config
    np.testing.assert_array_equal(baseline.data.waveform.symbol_indices,w.symbol_indices)
    np.testing.assert_array_equal(baseline.data.waveform.endpoint_standard_normals,w.endpoint_standard_normals)
    unchanged=w.symbol_indices!=0
    np.testing.assert_array_equal(baseline.data.waveform.symbol_endpoint_values[unchanged],w.symbol_endpoint_values[unchanged])
    np.testing.assert_array_equal(w.final[::c.samples_per_ui],w.symbol_endpoint_values)
    np.testing.assert_array_equal(split.data.arrays['segments'][:,0],w.symbol_endpoint_values[:-1])
    np.testing.assert_array_equal(split.data.arrays['segments'][:,-1],w.symbol_endpoint_values[1:])
    ids=split.data.arrays['endpoint_component_ids'];bottom=w.symbol_indices==0
    assert set(ids[bottom])=={0,1};assert set(ids[~bottom])=={0}
    expected=np.where(ids==0,-.5,.5)[bottom]+.1*w.endpoint_standard_normals[bottom]
    np.testing.assert_array_equal(w.symbol_endpoint_values[bottom],expected)
    # The configured 0.5/0.5 reference weights are not fitted occurrence counts.
    e=analyze_run(split,split.eh_settings)
    assert [r['weight'] for r in e.components if r['estimate_type']=='prescribed' and r['level_id']==0]==[.5,.5]


def test_edits_propagate_and_fitter_receives_only_samples_and_known_k(monkeypatch):
    import dual_tail_characterization.eye_height as eh
    r=record('EH Combined Small Openings');raw=r.snapshot.to_dict()
    for row in raw['level_components']:
        if row['level_id']==3:row['sigma']=.31
    s=ExperimentConfig.parse(raw);changed=replace(r,snapshot=s,data=generate_experiment(s))
    mask=r.data.waveform.symbol_indices!=3
    np.testing.assert_array_equal(changed.data.waveform.symbol_endpoint_values[mask],r.data.waveform.symbol_endpoint_values[mask])
    assert changed.data.arrays['endpoint_sigmas'][~mask].tolist()==[.31]*sum(~mask)
    calls=[];original=eh.fit_gaussian_mixture
    def spy(samples,k,settings):
        assert samples.ndim==1;calls.append(k)
        return original(samples,k,settings)
    monkeypatch.setattr(eh,'fit_gaussian_mixture',spy)
    result=eh.analyze_run(changed,changed.eh_settings)
    assert calls==[2,1,1,1]
    changed=replace(changed,eh_result=result);before=changed.data.waveform.final.copy();counts=None
    for mode in ('Raw Counts','Smooth Eye'):
        arrays=render_run(Figure(),changed,replace(changed.plot_settings,eye_rendering=mode))
        if counts is None:counts=arrays['counts']
        else:np.testing.assert_array_equal(counts,arrays['counts'])
        assert changed.eh_result is result
    np.testing.assert_array_equal(before,changed.data.waveform.final)


@pytest.mark.parametrize('mutation',['weight','negative','duplicate','missing','sigma','mode'])
def test_invalid_components_fail(mutation):
    raw=stress_preset('EH Baseline',n_symbols=32).to_dict()
    if mutation=='weight':raw['level_components'][0]['weight']=.8
    elif mutation=='negative':raw['level_components'][0]['weight']=-1
    elif mutation=='duplicate':raw['level_components'].append(raw['level_components'][0].copy())
    elif mutation=='missing':raw['level_components'].pop()
    elif mutation=='sigma':raw['level_components'][0]['sigma']=-.1
    else:raw['mode']='history_endpoints'
    with pytest.raises(ValueError):ExperimentConfig.parse(raw)


def test_ordinary_level_edits_and_worker_chain_preserve_saved_snapshot():
    s=clear_preset();raw=s.to_dict();raw['levels'][3]['sigma']=.3;raw['base'].update(n_symbols=64,samples_per_ui=16)
    edited=ExperimentConfig.parse(raw);data=generate_experiment(edited)
    assert edited.config.endpoint_sigmas[3]==.3
    assert np.all(data.arrays['endpoint_sigmas'][data.waveform.symbol_indices==3]==.3)
    c=RunController();s=stress_preset('EH High RJ Closed',n_symbols=128)
    r=c.start(s,PlotSettings(time_bins_per_ui=16),'runs/test',eh_settings=stress_settings(s))
    c.executor.shutdown(wait=True)
    while not c.events.empty():c.accept(c.events.get_nowait())
    r=c.records[r.run_id]
    assert r.data is not None and r.eh_result is not None and c.selected_id==r.run_id
    draft=s.to_dict();draft['level_components'][3]['sigma']=.2;c.mark_inputs(ExperimentConfig.parse(draft))
    assert c.is_stale(r) and r.snapshot==s and r.eh_result.rows[-3]['EH']<0
    c.close()
