"""Physical-quantity-aware descriptive tail-based VEC (not compliance VEC)."""
import hashlib
import json
import math

VEC_FORMULA_VERSION = 'tail-vec-physical-quantity-v2'


def vec_metadata(*, unit, amplitude_quantity=None, common_impedance_reference=None, calibration=None):
    cal = calibration or {}
    quantity = amplitude_quantity or cal.get('quantity')
    reference = common_impedance_reference or cal.get('common_impedance_reference')
    result = dict(amplitude_quantity=quantity, amplitude_unit=unit,
                  common_impedance_reference=reference, amplitude_calibration=cal,
                  vec_log_factor=None, vec_convention='unavailable',
                  vec_formula_version=VEC_FORMULA_VERSION, vec_metadata_status='unavailable',
                  vec_metadata_reason='Explicit physical quantity metadata is required')
    if amplitude_quantity and cal.get('quantity') not in (None, 'unspecified', amplitude_quantity):
        result['vec_metadata_reason'] = 'Conflicting physical quantity metadata'
    elif unit in ('dBm', 'dBW', 'dB'):
        result['vec_metadata_reason'] = 'Logarithmic samples require conversion to a calibrated linear quantity first'
    elif quantity == 'electrical_voltage':
        if unit not in ('V', 'mV', 'uV', '\u03bcV'):
            result['vec_metadata_reason'] = 'Electrical voltage requires linear voltage units'
        elif not isinstance(reference, str) or not reference.strip():
            result['vec_metadata_reason'] = 'Explicit common impedance reference is required'
        else:
            result.update(vec_log_factor=20, vec_convention='electrical_voltage_common_impedance', vec_metadata_status='available', vec_metadata_reason='Explicit electrical voltage under a common impedance reference')
    elif quantity == 'linear_optical_power':
        if unit not in ('W', 'mW', 'uW', 'V', 'mV', 'uV', '\u03bcV'):
            result['vec_metadata_reason'] = 'Incompatible units for a linear optical-power representation'
        elif cal.get('quantity') != quantity or cal.get('calibrated') is not True or not str(cal.get('provenance', '')).strip():
            result['vec_metadata_reason'] = 'Explicit linear optical-power calibration and provenance are required'
        else:
            result.update(vec_log_factor=10, vec_convention='calibrated_linear_optical_power', vec_metadata_status='available', vec_metadata_reason='Explicit calibrated linear optical-power representation; voltage units may be proportional to optical power')
    return result


def tail_based_vec(spacing, height, *, unit, amplitude_quantity=None, common_impedance_reference=None, calibration=None, tail_support='supported'):
    result = vec_metadata(unit=unit, amplitude_quantity=amplitude_quantity,
                          common_impedance_reference=common_impedance_reference, calibration=calibration)
    result.update(tail_based_VEC_dB=None, VEC_status='unavailable', VEC_reason=result['vec_metadata_reason'])
    if spacing is None or height is None:
        result.update(VEC_status='unavailable', VEC_reason='Spacing or signed EH is unavailable')
    elif not math.isfinite(spacing) or not math.isfinite(height):
        result.update(VEC_status='invalid_nonfinite', VEC_reason='Spacing and signed EH must be finite')
    elif height <= 0:
        result.update(VEC_status='closed', VEC_reason='Signed EH is nonpositive; no floor or absolute value applied')
    elif spacing <= 0:
        result.update(VEC_status='invalid_level_ordering', VEC_reason='Mean spacing must be positive')
    elif tail_support != 'supported':
        result.update(VEC_status='inadequate_tail_support', VEC_reason='Full-quantile EH tail population is unsupported')
    elif result['vec_metadata_status'] == 'available':
        value = result['vec_log_factor'] * (math.log10(spacing) - math.log10(height))
        result.update(tail_based_VEC_dB=value if math.isfinite(value) else None,
                      VEC_status=('EH_exceeds_mean_spacing' if height > spacing else 'available') if math.isfinite(value) else 'invalid_nonfinite',
                      VEC_reason='Signed full-quantile EH; descriptive tail-based closure, not standardized compliance VEC')
    return result


def vec_signature(waveform_source, task1_source, metadata):
    payload = dict(waveform_source_signature=waveform_source, task1_signature=task1_source,
                   vec_formula_version=VEC_FORMULA_VERSION, physical_quantity_metadata=metadata)
    return hashlib.sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()
