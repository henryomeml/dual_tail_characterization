from dataclasses import replace,asdict
from types import SimpleNamespace
import json
import numpy as np
import pytest
from test_eye_timing import record
from dual_tail_characterization.amplitude_metrics import summarize_levels,moment_metrics,compute_amplitude_metrics,current_amplitude_metrics,amplitude_tables,phase_populations
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset
from dual_tail_characterization.run_controller import RunController


def moments(means,sigmas):
    return [dict(level_id=j,sample_count=100,mean=float(mu),median=float(mu),variance=float(sd*sd),standard_deviation=float(sd),status='available') for j,(mu,sd) in enumerate(zip(means,sigmas))]


def ehs(values):
    return [dict(EH=v,alpha_lower=.01,alpha_upper=.01,tail_support_status='supported') for v in values]


def test_equal_levels_and_distinct_linearity_metrics():
    eyes,signal=moment_metrics(moments([0,1,2,3],[.1]*4),ehs([.6]*3),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    for row in eyes:
        assert row['amplitude_Q']==pytest.approx(5)
        assert row['pair_SNR']==pytest.approx(50)
        assert row['pair_SNR_dB']==pytest.approx(10*np.log10(50))
        assert row['tail_based_VEC_dB']==pytest.approx(20*np.log10(1/.6))
    assert signal['normalized_spacings']==[1]*3
    assert signal['minimum_normalized_level_spacing']==pytest.approx(1)
    assert signal['endpoint_PAM4_linearity']==pytest.approx(1)
    _,signal=moment_metrics(moments([0,.9,2.1,3],[.1]*4),ehs([.5]*3),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    assert signal['minimum_normalized_level_spacing']==pytest.approx(.9)
    assert signal['endpoint_PAM4_linearity']==pytest.approx(.8)


def test_unequal_noise_closed_excess_EH_and_ordering():
    eyes,_=moment_metrics(moments([0,1,2,3],[.1,.2,.3,.4]),ehs([-.1,1.2,.5]),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    for i,row in enumerate(eyes):
        assert row['amplitude_Q']==pytest.approx(1/([.1,.2,.3,.4][i]+[.1,.2,.3,.4][i+1]))
        assert row['pair_SNR']==pytest.approx(1/([.1,.2,.3,.4][i]**2+[.1,.2,.3,.4][i+1]**2))
    assert eyes[0]['VEC_status']=='closed' and eyes[0]['tail_based_VEC_dB'] is None
    assert eyes[1]['tail_based_VEC_dB']<0 and eyes[1]['VEC_status']=='EH_exceeds_mean_spacing'
    eyes,signal=moment_metrics(moments([0,2,1,3],[.1]*4),ehs([.5]*3),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    assert eyes[1]['level_ordering']=='invalid' and eyes[1]['pair_SNR'] is None and eyes[1]['amplitude_Q'] is None
    assert signal['endpoint_PAM4_linearity'] is None and signal['minimum_normalized_level_spacing'] is None
    assert signal['adjacent_spacings']==[2,-1,2]


def test_mixed_full_population_exact_moments():
    # 1/4*[−2,0] + 3/4*[2,4]: component means −1,3, component variances 1.
    x=np.r_[[-2.,0.],np.tile([2.,4.],3)]
    row=summarize_levels([x],'V')[0]
    expected_mean=.25*(-1)+.75*3
    expected_var=1+.25*(-1-expected_mean)**2+.75*(3-expected_mean)**2
    assert row['mean']==expected_mean==2 and row['variance']==expected_var==4
    assert row['standard_deviation']==2 and row['sample_count']==8
    assert row['median']==2 # No component selection, quantile truncation or Gaussian floor.


def test_zero_noise_missing_level_and_json_excel_encoding():
    eyes,signal=moment_metrics(moments([0,1,2,3],[0]*4),ehs([1]*3),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    assert eyes[0]['amplitude_Q'] is None and eyes[0]['amplitude_Q_status']=='positive_infinity_zero_noise'
    assert eyes[0]['pair_SNR_dB'] is None and eyes[0]['pair_SNR_dB_status']=='positive_infinity_zero_noise'
    json.dumps(dict(eyes=eyes,signal=signal),allow_nan=False)
    from dual_tail_characterization.amplitude_gui import display_eye_rows
    assert display_eye_rows(SimpleNamespace(eyes=eyes))[0]['amplitude_Q'].startswith('∞')
    levels=summarize_levels([[],[1,1]],'V');eyes,signal=moment_metrics(levels,ehs([None]),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    assert eyes[0]['status']=='absent_level' and signal['spacing_status']=='invalid_or_missing_levels'


def test_optical_calibration_power_averaging_and_invalid_powers():
    calibration=dict(quantity='linear_optical_power',calibrated=True,provenance='known linear mW fixture calibration')
    stats=dict(acquired_waveform_mean_power=2.4,phase_selected_mean_power=2.5,nominal_symbol_center_mean_power=2.6,populations={'rule':'fixture populations'})
    _,signal=moment_metrics(moments([1,2,3,4],[.1]*4),ehs([.5]*3),unit='mW',calibration=calibration,power_statistics=stats)
    assert signal['OMA_outer']==3 and signal['ER']==4 and signal['ER_dB']==pytest.approx(10*np.log10(4))
    assert signal['acquired_waveform_mean_power']==2.4 and signal['nominal_symbol_center_mean_power']==2.6
    for unit,cal in [('V',calibration),('mW',None),('dBm',calibration)]:
        _,s=moment_metrics(moments([1,2,3,4],[.1]*4),ehs([.5]*3),unit=unit,calibration=cal,power_statistics=stats)
        assert s['OMA_outer'] is None and s['ER'] is None and s['acquired_waveform_mean_power'] is None
    _,s=moment_metrics(moments([0,1,2,3],[.1]*4),ehs([.5]*3),unit='mW',calibration=calibration)
    assert s['ER'] is None and s['ER_status']=='nonpositive_or_missing_outer_powers' and s['OMA_outer']==3
    _,s=moment_metrics(moments([1,2,3,4],[.1]*4),ehs([.5]*3),unit='mW',calibration=calibration,power_statistics=dict(stats,negative_sample_count=1))
    assert s['ER'] is None and s['optical_status']=='invalid_negative_power_samples'


def test_calibration_schema_roundtrip():
    raw=clear_preset().to_dict();raw['base']['amplitude_unit']='mW';raw['amplitude_calibration']=dict(quantity='linear_optical_power',calibrated=True,provenance='traceable fixture scale')
    snap=ExperimentConfig.parse(raw);assert snap.to_dict()['amplitude_calibration']==raw['amplitude_calibration']
    raw['base']['amplitude_unit']='V'
    assert ExperimentConfig.parse(raw).config.amplitude_unit=='V'
    raw['base']['amplitude_unit']='dBm'
    with pytest.raises(ValueError,match='requires W or mW'):ExperimentConfig.parse(raw)


def test_zero_noise_excel_status_roundtrip(tmp_path):
    from dual_tail_characterization.validation_workbook import write_workbook
    from openpyxl import load_workbook
    levels=moments([0,1,2,3],[0]*4);eyes,signal=moment_metrics(levels,ehs([1]*3),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
    tables=amplitude_tables(SimpleNamespace(eyes=eyes,levels=levels,signal=signal))
    write_workbook([t.export_table() for t in tables],tmp_path)
    book=load_workbook(tmp_path/'validation_results.xlsx',read_only=True,data_only=True)
    records=list(book['Eye_Amplitude_Metrics'].values);row=dict(zip(records[0],records[1]))
    assert row['amplitude_Q'] is None and row['pair_SNR'] is None
    assert row['amplitude_Q_status']==row['pair_SNR_status']=='positive_infinity_zero_noise'
    book.close()


def test_actual_waveform_same_EH_populations_and_no_mutation(record):
    before=record.data.waveform.final.copy();old_sp=record.shared_phase_result
    result=compute_amplitude_metrics(record);samples,_=phase_populations(record,old_sp.final_phase_ui)
    for j,row in enumerate(result.levels):
        assert row['sample_count']==len(samples[j]);assert row['mean']==np.mean(samples[j]);assert row['variance']==np.var(samples[j])
    for row in result.eyes:
        authoritative=next(v for v in old_sp.eyes if v['stage']=='final' and v['eye_id']==row['eye_id'])
        assert row['EH']==authoritative['EH']
    other=compute_amplitude_metrics(replace(record,plot_settings=replace(record.plot_settings,display_phase=.21),eh_result=object(),ew_result=object()))
    assert result==other and record.shared_phase_result is old_sp
    assert result.signal['ER'] is None
    np.testing.assert_array_equal(record.data.waveform.final,before)
    assert {t.sheet_name for t in amplitude_tables(result)}=={'Eye_Amplitude_Metrics','Level_Amplitude_Summary','Signal_Amplitude_Summary'}
    json.dumps(asdict(result),allow_nan=False)


def test_reject_stale_dependency_and_controller_result(record):
    result=compute_amplitude_metrics(record);cached=replace(record,amplitude_result=result)
    assert current_amplitude_metrics(cached) is result
    stale=replace(cached,shared_phase_settings=replace(cached.shared_phase_settings,alpha_lower=.02))
    assert current_amplitude_metrics(stale) is None
    for r in (stale,replace(cached,run_id='wrong'),replace(cached,shared_phase_result=replace(cached.shared_phase_result,source_signature='wrong'))):
        with pytest.raises(ValueError):compute_amplitude_metrics(r)
    controller=RunController();controller.records[record.run_id]=cached
    try:
        controller.set_shared_phase_settings(record.run_id,stale.shared_phase_settings)
        assert controller.records[record.run_id].amplitude_result is None
        controller.accept((record.run_id,record.token,'amplitude',result))
        assert controller.records[record.run_id].amplitude_result is None
    finally:controller.close()


def test_invalid_inputs_fail():
    with pytest.raises(ValueError):summarize_levels([[float('nan')]],'V')
    bad=moments([0,1],[.1,.1]);bad[0]['variance']=-1
    with pytest.raises(ValueError):moment_metrics(bad,ehs([.5]),unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm fixture')
