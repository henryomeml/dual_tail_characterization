"""Saved-run Tk smoke for VEC controls/cache/display; no waveform simulation."""
import json
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from amplitude_validation import load_saved_record
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import SEPARATED_CENTERS_NAME
from dual_tail_characterization.amplitude_metrics import compute_amplitude_metrics

out=Path('runs/claim16_vec_v2');out.mkdir(parents=True,exist_ok=True)
root=tk.Tk();app=PamApplication(root);errors=[]
root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
try:
    app.preset_var.set(SEPARATED_CENTERS_NAME);app.choose_preset();root.update()
    snap=app.gather_snapshot()
    assert snap.to_dict()['amplitude_quantity']=='electrical_voltage'
    assert snap.to_dict()['common_impedance_reference']
    app.fields['amplitude_unit'].set('V');app.fields['amplitude_quantity'].set('linear_optical_power')
    app.fields['optical_calibration_provenance'].set('Illustrative proportional photodetector calibration; UI test only')
    optical=app.gather_snapshot().to_dict()
    assert optical['amplitude_quantity']=='linear_optical_power' and optical['base']['amplitude_unit']=='V'
    # The historical snapshot remains unclassified, even though its units say V.
    r=load_saved_record(Path('drawings/dual_tail_overlay'),out/'gui_saved_run')
    result=compute_amplitude_metrics(r)
    assert all(row['tail_based_VEC_dB'] is None and row['VEC_status']=='unavailable' for row in result.eyes)
    r=replace(r,amplitude_result=result);app.controller.records[r.run_id]=r;app.controller.selected_id=r.run_id
    app.amplitude_panel.refresh();root.update()
    assert 'unavailable' in app.amplitude_panel.status.get()
    assert not errors,errors
    (out/'gui_smoke.json').write_text(json.dumps(dict(passed=True,explicit_electrical_controls=True,calibrated_optical_voltage_controls=True,historical_voltage_not_guessed=True,saved_run_display=True,simulation_performed=False,callback_errors=errors),indent=2))
    print('Saved-run VEC GUI smoke passed')
finally:
    app.controller.close();root.destroy()
