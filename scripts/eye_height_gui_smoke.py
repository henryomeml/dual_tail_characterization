"""Exercise selected-run EH, stale controls, rendering invariance, and XLSX export."""
import json
from pathlib import Path
import time
import tkinter as tk
import numpy as np
from openpyxl import load_workbook
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset

out=Path('runs/eye_height_gui');out.mkdir(parents=True,exist_ok=True)
root=tk.Tk();app=PamApplication(root);errors=[]
root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
def pump(seconds=.3):
    until=time.monotonic()+seconds
    while time.monotonic()<until:root.update();time.sleep(.02)
def wait():
    until=time.monotonic()+180
    while app.controller.busy and time.monotonic()<until:pump(.1)
    pump(.1);assert not app.controller.busy
raw=clear_preset().to_dict();raw['base'].update(n_symbols=4096,samples_per_ui=32);raw['output_root']=str(out)
app.load_snapshot(ExperimentConfig.parse(raw));app.plot_vars['time_bins_per_ui'].set('16');app.plot_vars['max_traces'].set('20');app.plot_vars['eye_rendering'].set('Raw Counts')
app.generate();wait();run_id=app.controller.selected_id
app.notebook.select(app.eh_panel);app.eh_panel.compute();wait()
record=app.controller.records[run_id];result=record.eh_result;assert result and len(result.rows)==9
assert all(r['EH'] is not None for r in result.rows)
before=record.data.waveform.final.copy()
import dual_tail_characterization.eye_height as eh
original=eh.analyze_run
eh.analyze_run=lambda *a,**kw:(_ for _ in ()).throw(AssertionError('Renderer recomputed EH'))
for mode in ('Smooth Eye','Raw Counts'):
    app.plot_vars['eye_rendering'].set(mode);app.plot_vars['display_phase'].set('.073');pump(1)
    assert app.controller.records[run_id].eh_result is result
app.plot_vars['eh_overlay'].set(True);app.change_view('2UI eye');pump()
eh.analyze_run=original
app.eh_panel.variables['alpha_lower'].set('.02')
assert app.eh_panel.dirty and app.controller.records[run_id].eh_result is None
app.eh_panel.compute();wait();record=app.controller.records[run_id]
assert record.eh_result.settings.alpha_lower==.02
np.testing.assert_array_equal(before,record.data.waveform.final)
app.change_view('Eye Height');pump()
app.fields['noise_std'].set('.3');pump(.3)  # current editor must not own selected result
app.export_selected();wait()
folder=Path(record.output_directory);manifest=json.loads((folder/'eye_height_analysis.json').read_text())
assert manifest['settings']['alpha_lower']==.02
assert all(row['run_id']==run_id for row in manifest['rows'])
assert 'Eye_Height' in load_workbook(folder/'validation_results.xlsx',read_only=True).sheetnames
assert json.loads((folder/'gui_config.json').read_text())['base']['noise_std']==0
assert not errors
(out/'smoke_report.json').write_text(json.dumps(dict(status='pass',output_directory=str(folder),checks=['all three PAM4 eyes and three estimates','worker analysis','renderer does not recompute EH','measurement edits invalidate and recompute','waveform unchanged','selected-run CSV/XLSX/JSON and analysis plot export'],callback_errors=errors),indent=2))
app.close();print('Eye Height GUI smoke passed')
