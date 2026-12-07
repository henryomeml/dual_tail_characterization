"""Real-Tk selected-run refinement, overlays, responsiveness and export smoke."""
import json,time
from pathlib import Path
import tkinter as tk
import numpy as np
from openpyxl import load_workbook
from dual_tail_characterization.gui import PamApplication
from shared_phase_validation import snapshot

out=Path('runs/amplitude_gui_smoke');out.mkdir(parents=True,exist_ok=True)
root=tk.Tk();app=PamApplication(root);errors=[];root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))

def pump(seconds=.2):
    end=time.monotonic()+seconds
    while time.monotonic()<end:root.update();time.sleep(.01)

def wait():
    end=time.monotonic()+240;ticks=0
    while app.controller.busy and time.monotonic()<end:pump(.1);ticks+=1
    pump(.2);assert not app.controller.busy;return ticks

from dual_tail_characterization.experiment_config import separated_centers_preset,SEPARATED_CENTERS_NAME
assert SEPARATED_CENTERS_NAME in app.preset_box['values']
app.preset_var.set(SEPARATED_CENTERS_NAME);app.choose_preset()
assert app.preset_var.get()==SEPARATED_CENTERS_NAME
assert app.gather_snapshot().snapshot_json==separated_centers_preset().snapshot_json
app.fields['output_root'].set(str(out));app.plot_vars['max_traces'].set('15');app.plot_vars['time_bins_per_ui'].set('32')
app.generate(compute_eh=True);wait();rid=app.controller.selected_id;app.notebook.select(app.shared_phase_panel)
wave=app.controller.records[rid].data.waveform.final.copy()
fixed_eh=app.controller.records[rid].eh_result;assert fixed_eh is not None
app.fields['seed'].set('999');pump()
assert app.controller.is_stale(app.controller.records[rid])
app.shared_phase_panel.compute();ticks=wait();r=app.controller.records[rid];result=r.shared_phase_result
assert result.status=='converged' and result.center_eye_id==result.final_min_eye_id==1
assert r.eh_result is fixed_eh
assert ticks>0
app.shared_phase_panel.compute_timing();geometry_ticks=wait();r=app.controller.records[rid];timing=r.eye_timing_result
assert timing is not None and timing.status=='available' and geometry_ticks>0
assert len(app.shared_phase_panel.geometry.rows)==3 and len(app.shared_phase_panel.skew.rows)==3
assert r.shared_phase_result is result and r.eh_result is fixed_eh
assert np.all(np.diff([v['independent_center_ui'] for v in timing.rows])>.005)
app.notebook.select(app.amplitude_panel);app.amplitude_panel.compute();amplitude_ticks=wait();r=app.controller.records[rid];amplitude=r.amplitude_result
assert amplitude is not None and amplitude_ticks>0
assert r.shared_phase_result is result and r.eye_timing_result is timing and r.eh_result is fixed_eh
assert len(app.amplitude_panel.eyes.rows)==3 and len(app.amplitude_panel.levels.rows)==4
assert amplitude.signal['ER'] is None and amplitude.signal['OMA_outer'] is None
assert amplitude.eyes[1]['EH']==next(v['EH'] for v in result.eyes if v['eye_id']==1 and v['stage']=='final')

app.plot_vars['display_phase'].set('.073');app.change_view('2UI eye');pump(.5)
assert app.controller.records[rid].shared_phase_result is result
lines=[line for line in app.figure.axes[0].lines if line.get_label().startswith('Shared phase:')]
assert len(lines)==2
centers=[line for line in app.figure.axes[0].lines if line.get_label().startswith('Eye ') and line.get_label().endswith(' center')]
assert len(centers)==3
assert not any(line.get_color()=='tab:orange' for line in app.figure.axes[0].lines)
for line,row in zip(centers,timing.rows):assert line.get_xdata()[0]==row['independent_center_ui']-.073
assert app.controller.records[rid].eye_timing_result is timing
assert lines[0].get_xdata()[0]==result.initial_phase_ui-.073
assert lines[1].get_xdata()[0]==result.final_phase_ui-.073
assert len(app.shared_phase_panel.iterations.rows)==len(result.iterations)
assert len(app.shared_phase_panel.eyes.rows)==len(result.eyes)
app.change_view('Eye Center Offsets');pump()
assert app.figure.axes[0].get_ylabel()=='Timing offset from shared phase (UI)'
assert app.controller.records[rid].eye_timing_result is timing
app.export_selected();wait();folder=Path(r.output_directory)
book=load_workbook(folder/'validation_results.xlsx',read_only=True)
assert {'Shared_Phase_Settings','Shared_Phase_Iterations','Shared_Phase_Eyes','Eye_Timing_Geometry','Eye_Timing_Skew','Eye_Amplitude_Metrics','Level_Amplitude_Summary','Signal_Amplitude_Summary'}<=set(book.sheetnames);book.close()
saved=json.loads((folder/'shared_phase_analysis.json').read_text());config=json.loads((folder/'gui_config.json').read_text())
assert saved['status']=='converged' and config['base']['seed']==123
assert saved['final_phase_ui']==result.final_phase_ui
assert (folder/'shared_phase_diagnostics.png').exists()
assert (folder/'eye_timing_geometry.png').exists()
assert (folder/'eye_center_offsets.png').exists()
assert json.loads((folder/'gui_config.json').read_text())['preset_name']==SEPARATED_CENTERS_NAME
saved_timing=json.loads((folder/'eye_timing_analysis.json').read_text())
assert saved_timing['center_spread_ui']==timing.center_spread_ui
assert saved_timing['task1_signature']==timing.task1_signature
saved_amplitude=json.loads((folder/'amplitude_analysis.json').read_text())
assert saved_amplitude['run_id']==rid and saved_amplitude['metadata']['task1_signature']==amplitude.task1_signature
assert saved_amplitude['eyes'][0]['amplitude_Q']==amplitude.eyes[0]['amplitude_Q']
assert app.controller.records[rid].amplitude_result is amplitude
app.fields['amplitude_unit'].set('mW');app.fields['amplitude_quantity'].set('linear_optical_power');app.fields['optical_calibration_provenance'].set('known linear mW fixture calibration');pump()
assert app.gather_snapshot().to_dict()['amplitude_calibration']['calibrated']
assert app.controller.records[rid].amplitude_result is amplitude and amplitude.signal['ER'] is None
np.testing.assert_array_equal(wave,app.controller.records[rid].data.waveform.final)
app.shared_phase_panel.variables['initial_phase_ui'].set('1.01');assert app.controller.records[rid].shared_phase_result is None
assert app.controller.records[rid].eye_timing_result is None
assert not app.shared_phase_panel.geometry.rows
assert app.controller.records[rid].amplitude_result is None
assert not app.amplitude_panel.eyes.rows and not app.amplitude_panel.levels.rows
assert not errors
(out/'smoke_report.json').write_text(json.dumps(dict(status='pass',run_id=rid,output_directory=str(folder),worker_ui_pump_ticks=ticks,geometry_worker_ui_pump_ticks=geometry_ticks,amplitude_worker_ui_pump_ticks=amplitude_ticks,callback_errors=errors,checks=['saved run despite draft seed edits','background worker remains responsive','initial and final overlays project display phase only','iteration and eye tables','selected-run workbook/JSON/figure export','measurement edit invalidates result','saved waveform unchanged','named preset loads exact full configuration','all three centers separated and ordered','lane midpoint markers omitted','offset figure uses cached run','amplitude computation responsive','three amplitude tables','amplitude selected-run workbook JSON export','Task 1 Task 2 fixed EH identities unchanged','optical metadata draft is explicit and cannot relabel saved V data','amplitude stale invalidation','three timing geometry rows and pairwise matrix','Task 1 and fixed EH preserved','center overlays respect display projection','timing workbook JSON and figure export','Task 1 edit invalidates timing']),indent=2),encoding='utf-8')
app.close();print('Amplitude GUI smoke passed')
