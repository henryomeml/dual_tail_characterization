import numpy as np
import pytest
from types import SimpleNamespace
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.experiment_backend import RunData
from dual_tail_characterization.ew_timing_stress import generate_stressed_waveform,reference_components,fit_class_aware,quantile,probability
from dual_tail_characterization.eye_width import EWSettings,analyze_width
from dual_tail_characterization.lane_connector import connector


def snapshot(samples=128):
    raw=clear_preset().to_dict();raw['base'].update(n_symbols=512,samples_per_ui=samples,seed=2)
    for r in raw['levels']:r['sigma']=0
    return ExperimentConfig.parse(raw)


def test_waveform_warp_keeps_endpoints_and_actual_extractor_reuses_physical_events():
    s=snapshot();assignments={(3,0):.03,(0,3):.03,(2,0):.015,(0,2):.015}
    w,draws=generate_stressed_waveform(s,.5,assignments,5)
    again,repeat=generate_stressed_waveform(s,.5,assignments,5)
    np.testing.assert_array_equal(w.final,again.final)
    np.testing.assert_array_equal(w.final[::128],w.symbol_endpoint_values)
    rec=SimpleNamespace(snapshot=s,data=RunData('shared_endpoints',w,{},(),''),run_id='test',eh_result=None)
    reference=[];callback_calls=[]
    def before_fit(eye,amplitude,events,counts):
        reference.extend(reference_components(s,events,amplitude,assignments));callback_calls.append(eye)
    result=analyze_width(rec,EWSettings(eye_id=0,amplitude_source='manual',manual_amplitude=.5,min_accepted=2),before_fit=before_fit)
    assert callback_calls==[0]
    physical={}
    for event in result.crossings:
        assert event['acceptance_status']=='accepted'
        sid=event['source_segment_id'];pair=(event['start_level_id'],event['end_level_id'])
        if sid in physical:assert event['source_crossing_ui']==physical[sid]
        physical[sid]=event['source_crossing_ui']
        if pair in assignments:
            desired=sid+.5+draws['nominal_phase_ui'][sid]+draws['perturbation_ui'][sid]
            # Actual extraction uses linear interpolation of 128/UI samples.
            assert abs(event['source_crossing_ui']-desired)<1/s.config.samples_per_ui
            u0=draws['nominal_phase_ui'][sid];u1=u0+draws['perturbation_ui'][sid]
            lo=np.floor(u1*128)/128;hi=lo+1/128
            phase=np.where(np.array([lo,hi])<=u1,np.array([lo,hi])*u0/u1,u0+(np.array([lo,hi])-u1)*(1-u0)/(1-u1))
            a,b=pair;y=a+(b-a)*connector(phase,10.,.5)
            predicted=sid+.5+lo+(hi-lo)*(.5-y[0])/(y[1]-y[0])
            assert event['source_crossing_ui']==pytest.approx(predicted,abs=2e-12)
    assert all(0<c['low_ui']-(0 if c['edge']=='left' else 1)<=c['high_ui']-(0 if c['edge']=='left' else 1)<1 for c in reference)
    aware=fit_class_aware(result.crossings,set(assignments))
    changed=[dict(e,crossing_time_ui=e['crossing_time_ui']+.1) for e in result.crossings]
    shifted=fit_class_aware(changed,set(assignments))
    for a,b in zip(aware,shifted):assert b['low_ui']-a['low_ui']==pytest.approx(.1)
    # Zero stress is a separate path that exactly recovers the original samples.
    from dual_tail_characterization.waveform import generate_waveform
    zero,_=generate_stressed_waveform(s,.5,assignments,5,scale=0)
    np.testing.assert_array_equal(zero.final,generate_waveform(s.config).final)
    assert all(c['kind']=='point' for c in reference_components(s,result.crossings,.5,assignments,scale=0))
    with pytest.raises(ValueError,match='exclusions'):
        reference_components(s,[dict(result.crossings[0],acceptance_status='missing')],.5,assignments)


def test_point_uniform_generalized_inverse_jumps_gaps_and_uniform_mle():
    components=[dict(kind='uniform',weight=.4,low_ui=0.,high_ui=1.),dict(kind='point',weight=.6,low_ui=2.,high_ui=2.)]
    assert quantile(components,.2)==pytest.approx(.5)
    assert quantile(components,.4)==pytest.approx(1.)
    assert quantile(components,.41)==2.
    assert quantile(components,.99)==2.
    assert probability(components,2.,before=True)==pytest.approx(.4)
    events=[]
    for side in ['left','right']:
        for a,b,t in [(0,3,.2),(0,3,.4),(0,1,.5),(0,1,.5)]:events.append(dict(side=side,start_level_id=a,end_level_id=b,crossing_time_ui=t,acceptance_status='accepted'))
    fit=fit_class_aware(events,{(0,3)})
    uniform=next(c for c in fit if c['edge']=='left' and c['kind']=='uniform')
    assert (uniform['low_ui'],uniform['high_ui'])==(.2,.4)
    atom=next(c for c in fit if c['edge']=='left' and c['kind']=='point')
    assert atom['low_ui']==atom['high_ui']==.5


def test_warp_rejects_invalid_intervals_and_preserves_deterministic_classes():
    s=snapshot()
    with pytest.raises(ValueError,match='interval'):
        generate_stressed_waveform(s,.5,{(3,0):.8},2)
    stressed,draws=generate_stressed_waveform(s,.5,{(3,0):.03},2)
    from dual_tail_characterization.waveform import generate_waveform
    clean=generate_waveform(s.config)
    for segment,(a,b) in enumerate(zip(clean.symbol_indices[:-1],clean.symbol_indices[1:])):
        if (a,b)!=(3,0):np.testing.assert_array_equal(stressed.final[segment*128:(segment+1)*128],clean.final[segment*128:(segment+1)*128])



def test_beta_reference_cdf_generalized_inverse_and_unchanged_uniform_fit():
    from scipy.stats import beta
    components=[dict(kind='beta22',weight=.7,low_ui=-.03,high_ui=.03),dict(kind='point',weight=.3,low_ui=.1,high_ui=.1)]
    grid=np.linspace(-.05,.12,100)
    expected=.7*beta.cdf(np.clip((grid+.03)/.06,0,1),2,2)+.3*(grid>=.1)
    np.testing.assert_allclose(probability(components,grid),expected,rtol=0,atol=2e-15)
    for p in [.01,.2,.5,.69]:
        assert quantile(components,p)==pytest.approx(-.03+.06*beta.ppf(p/.7,2,2),abs=2e-14)
    assert quantile(components,.71)==.1
    assert quantile(components,.99)==.1
    assert probability(components,.1,before=True)==pytest.approx(.7)
    # The misspecified fit still returns uniform sample extrema, never Beta.
    events=[dict(side=side,start_level_id=0,end_level_id=3,crossing_time_ui=t,acceptance_status='accepted') for side in ['left','right'] for t in [.2,.3,.31,.4]]
    for fitted in fit_class_aware(events,{(0,3)}):
        assert fitted['kind']=='uniform'
        assert (fitted['low_ui'],fitted['high_ui'])==(.2,.4)


def test_beta_changes_only_draw_law_and_keeps_zero_stress_and_uniform_compatibility():
    s=snapshot();assignments={(3,0):.03,(0,3):.03,(2,0):.015,(0,2):.015}
    default,old=generate_stressed_waveform(s,.5,assignments,4)
    explicit,uniform=generate_stressed_waveform(s,.5,assignments,4,law='uniform')
    b,draws=generate_stressed_waveform(s,.5,assignments,4,law='beta22')
    np.testing.assert_array_equal(default.final,explicit.final)
    np.testing.assert_array_equal(old['perturbation_ui'],uniform['perturbation_ui'])
    np.testing.assert_array_equal(b.symbol_indices,default.symbol_indices)
    np.testing.assert_array_equal(b.symbol_endpoint_values,default.symbol_endpoint_values)
    np.testing.assert_array_equal(draws['halfwidth_ui'],old['halfwidth_ui'])
    assert np.all(abs(draws['perturbation_ui'])<=draws['halfwidth_ui'])
    expected_rng=np.random.default_rng(np.random.SeedSequence([4,0x45575354]))
    expected=(2*expected_rng.beta(2,2,s.config.n_symbols-1)-1)*draws['halfwidth_ui']
    np.testing.assert_array_equal(draws['perturbation_ui'],expected)
    a,_=generate_stressed_waveform(s,.5,assignments,4,scale=0,law='beta22')
    from dual_tail_characterization.waveform import generate_waveform
    np.testing.assert_array_equal(a.final,generate_waveform(s.config).final)
