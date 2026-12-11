"""Real-Tk EW selected-run, stale dependency, rendering and export checks."""
import json,time
from pathlib import Path
import tkinter as tk
import numpy as np
from openpyxl import load_workbook
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig

out=Path('runs/ew_gui_smoke');out.mkdir(parents=True,exist_ok=True)
root=tk.Tk();app=PamApplication(root);errors=[];root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
def pump(seconds=.3):
    end=time.monotonic()+seconds
    while time.monotonic()<end:root.update();time.sleep(.01)
def wait():
    end=time.monotonic()+180
    while app.controller.busy and time.monotonic()<end:pump(.1)
    pump(.2);assert not app.controller.busy
raw=clear_preset().to_dict();raw['base'].update(n_symbols=2048,samples_per_ui=32);raw['output_root']=str(out)
app.load_snapshot(ExperimentConfig.parse(raw));app.plot_vars['time_bins_per_ui'].set('16');app.plot_vars['max_traces'].set('20');app.plot_vars['eye_rendering'].set('Raw Counts')
app.generate(compute_eh=True);wait();run_id=app.controller.selected_id
app.notebook.select(app.ew_panel);app.ew_panel.variables['eye_id'].set('1');app.ew_panel.compute();wait()
r=app.controller.records[run_id];assert r.ew_result and r.ew_result.rows[1]['EW_full_ui']>0
original=r.ew_result;wave=r.data.waveform.final.copy();eh=r.eh_result
import dual_tail_characterization.eye_width as module
analyze=module.analyze_width;module.analyze_width=lambda *a,**kw:(_ for _ in ()).throw(AssertionError('Replot recomputed EW'))
for mode in ('Smooth Eye','Raw Counts'):
    app.plot_vars['eye_rendering'].set(mode);app.plot_vars['display_phase'].set('.073');pump(.8)
    assert app.controller.records[run_id].ew_result is original
app.plot_vars['ew_overlay'].set(True);app.change_view('2UI eye');pump()
app.change_view('Eye Width');pump()
module.analyze_width=analyze
app.ew_panel.variables['reference_phase_ui'].set('1.1');assert app.controller.records[run_id].ew_result is None
app.ew_panel.compute();wait();assert app.controller.records[run_id].ew_result.settings.reference_phase_ui==1.1
app.eh_panel.variables['alpha_lower'].set('.02');assert app.controller.records[run_id].ew_result is None
app.eh_panel.compute();wait();assert app.controller.records[run_id].ew_result is None
app.ew_panel.compute();wait();r=app.controller.records[run_id];assert r.ew_result and r.ew_result.eh_dependency
np.testing.assert_array_equal(wave,r.data.waveform.final)
app.fields['seed'].set('999');pump(.3);assert app.controller.is_stale(r)
app.export_selected();wait();folder=Path(r.output_directory)
saved=json.loads((folder/'eye_width_analysis.json').read_text());config=json.loads((folder/'gui_config.json').read_text())
assert config['base']['seed']==123 and saved['rows']==list(r.ew_result.rows)
assert saved['settings']['reference_phase_ui']==1.1
book=load_workbook(folder/'validation_results.xlsx',read_only=True);assert {'Eye_Width','EW_Crossings','EW_Event_Status','EW_Components','EW_Settings','EW_Validation','Eye_Height','EW_Crossing_Classes'}<=set(book.sheetnames);book.close()
assert (folder/'ew_crossing_classes.csv').exists()
assert (folder/'ew_eye_1_diagnostics.png').exists()
assert not errors
(out/'smoke_report.json').write_text(json.dumps(dict(status='pass',run_id=run_id,output_directory=str(folder),checks=['worker extracts selected saved waveform','EW controls invalidate results','EH edits/recomputation invalidate dependent EW','renderer/display offset never recompute EW','raw waveform unchanged','selected-run CSV/JSON/XLSX export ignores later draft seed edits'],callback_errors=errors),indent=2))
app.close();print('EW GUI smoke passed')
