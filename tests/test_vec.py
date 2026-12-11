import math
import pytest
from dual_tail_characterization.vec import tail_based_vec,vec_metadata,VEC_FORMULA_VERSION
from dual_tail_characterization.amplitude_metrics import moment_metrics,current_amplitude_metrics,compute_amplitude_metrics
from dataclasses import replace
from test_eye_timing import record

E=dict(unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm common reference')
O=dict(unit='mW',amplitude_quantity='linear_optical_power',calibration=dict(quantity='linear_optical_power',calibrated=True,provenance='illustrative supplied linear-power calibration, not acquired data'))

@pytest.mark.parametrize('meta,factor',[(E,20),(O,10)])
def test_ratios(meta,factor):
    r=tail_based_vec(2,1,**meta)
    assert r['tail_based_VEC_dB']==pytest.approx(factor*math.log10(2),abs=1e-12)
    assert r['vec_log_factor']==factor and r['vec_formula_version']==VEC_FORMULA_VERSION
    assert tail_based_vec(1,1,**meta)['tail_based_VEC_dB']==0

@pytest.mark.parametrize('d,h,status',[(0,1,'invalid_level_ordering'),(-1,1,'invalid_level_ordering'),(1,0,'closed'),(1,-1,'closed'),(math.inf,1,'invalid_nonfinite'),(1,math.nan,'invalid_nonfinite'),(None,1,'unavailable')])
def test_invalid(d,h,status):
    r=tail_based_vec(d,h,**E);assert r['tail_based_VEC_dB'] is None and r['VEC_status']==status and r['VEC_reason']

def test_explicit_optical_voltage_and_no_unit_guess():
    assert tail_based_vec(2,1,**dict(O,unit='V'))['vec_log_factor']==10
    for args in [dict(unit='V'),dict(unit='V',amplitude_quantity='electrical_voltage'),dict(O,unit='dBm'),dict(O,calibration={}),dict(O,amplitude_quantity='electrical_voltage')]:
        r=tail_based_vec(2,1,**args)
        assert r['tail_based_VEC_dB'] is None and r['VEC_status']=='unavailable' and r['VEC_reason']

def test_cache_version_and_metadata_invalidation(record):
    r=compute_amplitude_metrics(record);cached=replace(record,amplitude_result=r)
    assert current_amplitude_metrics(cached)==r
    old=replace(r,metadata={k:v for k,v in r.metadata.items() if k!='vec_formula_version'})
    assert current_amplitude_metrics(replace(cached,amplitude_result=old)) is None
    raw=record.snapshot.to_dict();raw.update(amplitude_quantity='electrical_voltage',common_impedance_reference='50 ohm')
    from dual_tail_characterization.experiment_config import ExperimentConfig
    assert current_amplitude_metrics(replace(cached,snapshot=ExperimentConfig.parse(raw))) is None
