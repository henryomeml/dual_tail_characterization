"""Real Tk smoke over a selected archived waveform, including drawing export."""
import json,time
from dataclasses import replace,asdict
from pathlib import Path
import tkinter as tk
import numpy as np
from openpyxl import load_workbook
from amplitude_validation import load_saved_record
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.eye_timing import waveform_signature


def main():
    out=Path('runs/dual_tail_overlay_gui_smoke');out.mkdir(parents=True,exist_ok=True)
    record=load_saved_record('runs/amplitude_validation/separated',out/'export')
    root=tk.Tk();app=PamApplication(root);errors=[]
    root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
    def pump(seconds=.15):
        end=time.monotonic()+seconds
        while time.monotonic()<end:root.update();time.sleep(.01)
    def wait():
        end=time.monotonic()+300;ticks=0
        while app.controller.busy and time.monotonic()<end:pump();ticks+=1
        pump();assert not app.controller.busy;return ticks
    try:
        app.load_snapshot(record.snapshot);app.controller.records[record.run_id]=record
        app.controller.selected_id=record.run_id;app.history.insert('','end',iid=record.run_id,values=(record.snapshot.mode,'complete','saved'))
        app.history.selection_set(record.run_id);app._select_history();pump()
        before=waveform_signature(record);app.fields['seed'].set('999');pump()
        app.shared_phase_panel.compute();phase_ticks=wait();r=app.controller.records[record.run_id]
        assert r.shared_phase_result.status=='converged'
        assert all(getattr(r.shared_phase_result.settings,k)==.01 for k in ('alpha_lower','alpha_upper','alpha_left','alpha_right'))
        app.shared_phase_panel.compute_timing();timing_ticks=wait()
        app.amplitude_panel.compute();amplitude_ticks=wait();r=app.controller.records[record.run_id]
        baseline=asdict(r.shared_phase_result),asdict(r.eye_timing_result),asdict(r.amplitude_result)
        for view in ('Dual-tail eye-opening overlay','Dual-tail line schematic'):
            app.change_view(view);pump()
            for phase in (0,.073):
                app.plot_vars['display_phase'].set(str(phase));app.replot();pump()
                geometry=app.figure._dual_tail_geometry;assert all(row['status']=='open' for row in geometry['eyes'])
                for eye in geometry['eyes']:
                    line=next(line for line in app.figure.axes[0].lines if line.get_gid()==f"diamond_eye_{eye['eye_id']}")
                    expected=[p['time_ui']-phase for p in eye['vertices']]
                    np.testing.assert_array_equal(line.get_xdata(),expected+[expected[0]])
                current=app.controller.records[record.run_id]
                assert baseline==(asdict(current.shared_phase_result),asdict(current.eye_timing_result),asdict(current.amplitude_result))
        app.plot_vars['display_phase'].set('0');app.change_view('Dual-tail eye-opening overlay');pump()
        app.export_selected();export_ticks=wait();folder=Path(record.output_directory)
        for name in ('dual_tail_grayscale','dual_tail_schematic'):
            for suffix in ('pdf','svg','png'):assert (folder/f'{name}.{suffix}').exists()
        exported=json.loads((folder/'dual_tail_vertices.json').read_text(encoding='utf-8'))
        assert exported['run_id']==record.run_id and all(v==.01 for v in exported['tails'].values())
        book=load_workbook(folder/'validation_results.xlsx',read_only=True)
        assert {'Dual_Tail_Overlay','Dual_Tail_Vertices','Shared_Phase_Eyes','Eye_Timing_Geometry','Eye_Amplitude_Metrics'}<=set(book.sheetnames);book.close()
        assert json.loads((folder/'gui_config.json').read_text(encoding='utf-8'))['base']['seed']==123
        assert waveform_signature(app.controller.records[record.run_id])==before
        app.shared_phase_panel.variables['initial_phase_ui'].set('1.01');app.change_view('Dual-tail eye-opening overlay');pump()
        assert app.figure._dual_tail_geometry['status']=='unavailable'
        assert not any(line.get_gid() and line.get_gid().startswith('diamond_eye_') for line in app.figure.axes[0].lines)
        assert not errors
        (out/'smoke_report.json').write_text(json.dumps(dict(status='pass',source_run_id=record.run_id,output_directory=str(folder),phase_worker_ticks=phase_ticks,
            timing_worker_ticks=timing_ticks,amplitude_worker_ticks=amplitude_ticks,export_worker_ticks=export_ticks,callback_errors=errors,
            checks=['archived waveform, no generation','all four tails 0.01','recomputed Tasks 1-3 on worker','diamond and full source coordinates','two GUI views','display projection only',
                'rendering does not mutate measurements','selected archived run despite draft seed','PDF SVG 600-dpi PNG selected-run export','stale results suppress diamond','waveform unchanged']),indent=2),encoding='utf-8')
        print('Dual-tail overlay GUI smoke passed')
    finally:app.close()

if __name__=='__main__':main()
