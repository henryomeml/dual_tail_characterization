from dataclasses import replace
import numpy as np
import pytest
from scipy.stats import norm
from matplotlib.figure import Figure
from dual_tail_characterization.eye_height import (EHSettings,analyze_populations,analyze_run,mixture_tail_quantile,mixture_probability,fit_gaussian_mixture)
from dual_tail_characterization.level_analysis import Components
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run


def fixture(n=2000,mode='shared_endpoints',sequence=None):
    raw=clear_preset(mode=mode).to_dict();raw['base'].update(n_symbols=n,samples_per_ui=32)
    if sequence is not None:
        raw['pattern']={'name':'explicit','sequence':sequence,'repeat':False}
    snapshot=ExperimentConfig.parse(raw)
    return RunRecord('eh-test','token',snapshot,PlotSettings(max_traces=12,time_bins_per_ui=16),'runs/eh-test','complete','now',data=generate_experiment(snapshot))


def analyze(refs,s=None,samples=None):
    return analyze_populations(samples or [np.linspace(p.means[0]-.1,p.means[0]+.1,100) for p in refs],refs,s or EHSettings(),run_id='analytic',unit='V')


def test_gaussian_boundaries_unequal_sigmas_and_targets():
    means=[0.,1.,2.,3.];sigmas=[.05,.12,.08,.2];s=EHSettings(alpha_lower=.023,alpha_upper=.007)
    refs=[Components([1],[m],[sd]) for m,sd in zip(means,sigmas)]
    for row in analyze(refs,s).rows:
        if row['estimate_type']!='prescribed':continue
        i=row['eye_id'];lo=means[i]+sigmas[i]*norm.isf(s.alpha_lower);hi=means[i+1]+sigmas[i+1]*norm.ppf(s.alpha_upper)
        assert row['lower_boundary']==pytest.approx(lo,abs=1e-12)
        assert row['upper_boundary']==pytest.approx(hi,abs=1e-12)
        assert row['EH']==pytest.approx(hi-lo,abs=1e-12)


def test_full_mixture_and_direct_survival_extreme_tail():
    p=Components([.99,.01],[0,2],[.1,.2])
    for alpha in (.01,1e-12,1e-18):
        x=mixture_tail_quantile(p,alpha,upper=True)
        assert mixture_probability(p,x,survival=True)==pytest.approx(alpha,rel=1e-7,abs=1e-25)
    assert mixture_tail_quantile(p,.001,upper=True)>2
    atom=Components([1],[2],[0])
    assert mixture_tail_quantile(atom,.01,upper=True)==2
    assert mixture_tail_quantile(atom,.01)==2


def test_outer_changes_leave_middle_eye_exact():
    base=[Components([1],[j],[.1]) for j in range(4)]
    a=analyze(base);top=base.copy();top[3]=Components([1],[3],[.2])
    split=base.copy();split[0]=Components([.5,.5],[-.2,.2],[.1,.1])
    prescribed=lambda r:[row for row in r.rows if row['estimate_type']=='prescribed']
    a,b,c=map(prescribed,(a,analyze(top),analyze(split)))
    assert b[2]['EH']<a[2]['EH'];assert c[0]['EH']<a[0]['EH']
    assert a[1]==b[1]==c[1]
    assert a[0]==b[0];assert a[2]==c[2]


def test_closed_absent_and_weak_empirical_tails():
    refs=[Components([1],[j*.1],[.1]) for j in range(3)]
    result=analyze_populations([np.arange(20)/100,np.array([]),np.arange(20)/100],refs,EHSettings(),run_id='small',unit='V')
    assert result.rows[0]['closure_status']=='closed' and result.rows[0]['EH']<0
    empirical=[r for r in result.rows if r['estimate_type']=='empirical']
    assert all(r['EH'] is None and r['closure_status']=='unavailable' for r in empirical)
    assert all(r['tail_support_status']=='weak' for r in empirical)
    assert empirical[0]['lower_N_alpha']==.2


def test_data_only_fitter_and_sampled_quantiles():
    rng=np.random.default_rng(67);n=40000
    samples=[rng.normal(j,.08,n) for j in range(4)]
    labels=rng.integers(0,2,n);samples[0]=np.where(labels==0,-.2,.2)+rng.normal(0,.08,n)
    refs=[Components([.5,.5],[-.2,.2],[.08,.08])]+[Components([1],[j],[.08]) for j in range(1,4)]
    result=analyze_populations(samples,refs,EHSettings(component_counts=(2,1,1,1)),run_id='sampled',unit='V')
    for row in result.rows:
        if row['estimate_type']=='prescribed':continue
        # At p=.01, N=40000 gives 400 expected tail observations; .012 V is
        # several standard errors even for the split population.
        assert abs(row['lower_boundary_error'])<.012
        assert abs(row['upper_boundary_error'])<.012
        assert abs(row['EH_error'])<.02
    p,meta=fit_gaussian_mixture(samples[0],2,EHSettings())
    assert meta['status']=='converged';assert p.means==pytest.approx([-.2,.2],abs=.01)
    q,_=fit_gaussian_mixture(samples[0],2,EHSettings());assert p==q


def test_fit_and_solver_failures_explicit(monkeypatch):
    import dual_tail_characterization.eye_height as eh
    with pytest.raises(RuntimeError,match='converge'):fit_gaussian_mixture(np.r_[np.arange(100),np.arange(100)+200],2,EHSettings(max_iterations=1))
    monkeypatch.setattr(eh,'mixture_tail_quantile',lambda *a,**kw:(_ for _ in ()).throw(RuntimeError('residual failed')))
    result=analyze([Components([1],[j],[.1]) for j in range(2)])
    assert result.rows[0]['EH'] is None and 'residual failed' in result.rows[0]['status']


def test_continuous_clock_labels_counts_and_renderer_invariance():
    record=fixture();w=record.data.waveform;result=analyze_run(record)
    assert sum(r['sample_count'] for r in result.populations)==w.config.n_symbols
    for population in result.populations:
        ids=np.array(population['source_observation_ids']);j=population['level_id']
        np.testing.assert_array_equal(w.symbol_indices[ids],j)
        np.testing.assert_array_equal(np.interp(w.symbol_centers[ids],w.time,w.final),w.symbol_endpoint_values[ids])
    assert result.rows[0]['displayed_coordinate_2ui_zero_offset']==1
    record=replace(record,eh_settings=result.settings,eh_result=result)
    before=w.final.copy();figure=Figure();raw=None
    for mode in ('Raw Counts','Smooth Eye'):
        arrays=render_run(figure,record,replace(record.plot_settings,eye_rendering=mode,display_phase=.073,eh_overlay=True))
        if raw is None:raw=arrays
        else:np.testing.assert_array_equal(arrays['counts'],raw['counts'])
        assert record.eh_result is result
    np.testing.assert_array_equal(w.final,before)
    # Moving away from endpoints invalidates endpoint reference, not empirical EH.
    off=analyze_run(record,EHSettings(phase_ui=.51))
    assert all(r['EH'] is None for r in off.rows if r['estimate_type']=='prescribed')
    assert all(r['EH'] is not None for r in off.rows if r['estimate_type']=='empirical')


def test_filtered_and_independent_reference_rules():
    filtered=fixture(mode='continuous_filter')
    result=analyze_run(filtered)
    assert all(r['EH'] is None for r in result.rows if r['estimate_type']=='prescribed')
    independent=fixture(mode='independent_lanes')
    with pytest.raises(ValueError,match='explicit'):analyze_run(independent)
    result=analyze_run(independent,EHSettings(phase_ui=0,conditioning='start'))
    assert sum(r['sample_count'] for r in result.populations)==len(independent.data.arrays['segments'])
    assert all('independent realizations' in r['population'] for r in result.rows)


def test_fractional_clock_sampling_and_valid_support():
    record=fixture(n=128);w=record.data.waveform;s=EHSettings(phase_ui=.123)
    result=analyze_run(record,s)
    values=np.interp((np.arange(128)+s.phase_ui)*w.config.symbol_period,w.time,w.final)
    for row in result.rows:
        if row['estimate_type']!='empirical':continue
        ids=result.populations[row['lower_level_id']]['source_observation_ids']
        assert 0 not in ids  # first requested point precedes first valid center
        assert row['lower_boundary']==np.quantile(values[ids],1-s.alpha_lower,method='linear')
    from dual_tail_characterization.eyes import extract_eye
    eye=extract_eye(w,2,phase_ui=.073)
    displayed=1+s.phase_ui-.5-.073
    k=eye.clock_start_symbols[0]
    assert eye.start_times[0]+displayed*w.config.symbol_period==pytest.approx((k+s.phase_ui)*w.config.symbol_period,rel=1e-13)


def test_selected_export_includes_measurements_and_blanks(tmp_path):
    from dual_tail_characterization.experiment_export import export_run
    from openpyxl import load_workbook
    import json,csv
    record=fixture(n=128)
    settings=EHSettings(phase_ui=.51,alpha_lower=.023,alpha_upper=.007)
    record=replace(record,output_directory=str(tmp_path),eh_settings=settings)
    before=record.data.waveform.final.copy();export_run(record)
    manifest=json.loads((tmp_path/'eye_height_analysis.json').read_text())
    assert manifest['settings']['alpha_lower']==.023
    assert manifest['settings']['phase_ui']==.51
    assert all(r['run_id']==record.run_id for r in manifest['rows'])
    rows=list(csv.DictReader((tmp_path/'eye_height.csv').open()))
    assert all(r['EH']=='' for r in rows if r['estimate_type']=='prescribed')
    assert all(r['EH']!='' for r in rows if r['estimate_type']=='empirical')
    workbook=load_workbook(tmp_path/'validation_results.xlsx',read_only=True)
    assert {'Eye_Height','EH_Components','EH_Settings'}<=set(workbook.sheetnames)
    workbook.close();np.testing.assert_array_equal(record.data.waveform.final,before)


@pytest.mark.parametrize('kw',[{'phase_ui':float('nan')},{'alpha_lower':0},{'alpha_upper':.5},{'variance_floor':0},{'component_counts':(0,)},{'max_iterations':0},{'conditioning':'amplitude'}])
def test_invalid_settings(kw):
    with pytest.raises(ValueError):EHSettings(**kw)
