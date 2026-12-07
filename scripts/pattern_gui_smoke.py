"""Display smoke test: source selection must not reset lane settings or export another run."""
import json
from pathlib import Path
import time
import tkinter as tk
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.test_patterns import CATALOG

out=Path('runs/pattern_validation/gui');out.mkdir(parents=True,exist_ok=True)
try:root=tk.Tk()
except tk.TclError as exc:
    (out/'smoke_report.json').write_text(json.dumps(dict(status='unavailable',reason=str(exc))))
    raise SystemExit(0)
app=PamApplication(root);errors=[];checks=[]
root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
def pump():root.update();time.sleep(.02)
def wait():
    until=time.monotonic()+180
    while app.controller.busy and time.monotonic()<until:pump()
    pump()
    if app.controller.busy:
        app.close()
        raise AssertionError("GUI worker did not finish within 180 seconds")

raw=clear_preset().to_dict();raw['base'].update(n_symbols=160,samples_per_ui=32);raw['output_root']=str(out)
draft=LaneDraft(ExperimentConfig.parse(raw));draft.rows[3].update(kappa=12,phase_shift=.04)
app.load_snapshot(draft.apply());app.plot_vars['time_bins_per_ui'].set('16')
base=app.gather_snapshot().to_dict()
app.pattern_var.set('PRBS13Q');app._pattern_changed();pump()
app.pattern_fields['offset_symbols'].set('8188')
selected=app.gather_snapshot()
for key in ('levels','lanes','lane_overrides'):assert selected.to_dict()[key]==base[key]
assert selected.to_dict()['pattern']['offset_symbols']==8188
app.generate();wait()
record=app.controller.records[app.controller.selected_id];assert record.data is not None
checks.append('PRBS13Q generation preserves lane and level settings at period boundary')
for section in ('Pattern metadata','Pattern ordered symbols','Pattern level counts','Pattern transition matrix','Pattern lane counts'):
    app.validation_section.set(section);app._show_validation();assert app.validation_table.rows
checks.append('pattern preview and retained count tables accessible')
# Change current draft source, then export the already selected run.
app.pattern_var.set('JP03B');app._pattern_changed();pump()
app.export_selected();wait()
saved=json.loads((Path(record.output_directory)/'gui_config.json').read_text())
assert saved['pattern']['name']=='PRBS13Q'
assert (Path(record.output_directory)/'validation_results.xlsx').exists()
checks.append('selected-run Excel export ignores current pattern edits')
# Standard PAM4 options unavailable for binary mode; custom square stays available.
app.load_snapshot(clear_preset(n=2));pump()
assert 'PRBS13Q' not in app.pattern_box['values'] and 'Custom Square Wave' in app.pattern_box['values']
app.pattern_var.set('Custom Square Wave');app._pattern_changed();assert app.gather_snapshot().to_dict()['pattern']['high_level']==1
checks.append('PAM2 mode restriction and custom square source')
app.load_snapshot(clear_preset('independent_lanes'));pump()
assert str(app.pattern_box.cget('state'))=='disabled'
checks.append('independent lanes cannot imply ordered symbol history')
app.load_snapshot(selected);pump()
assert app.gather_snapshot()==selected
checks.append('pattern settings and lane configuration round trip')
app.config_section.set('Test Pattern');app._show_config();pump()
try:
    from PIL import ImageGrab
    ImageGrab.grab(bbox=(root.winfo_rootx(),root.winfo_rooty(),root.winfo_rootx()+root.winfo_width(),root.winfo_rooty()+root.winfo_height())).save(out/'pattern_gui.png')
except ImportError:pass
assert not errors
(out/'smoke_report.json').write_text(json.dumps(dict(status='pass',checks=checks,callback_errors=errors),indent=2))
app.close();print('Pattern GUI smoke passed')
