"""Small numerical fixtures and optional real-Tk import/display smoke test."""
import argparse
import json
from pathlib import Path
import numpy as np


def fixtures(output):
    output.mkdir(parents=True, exist_ok=True)
    for name, samples, count in [('channel_a', 64, 48), ('channel_b', 40, 37)]:
        t = np.arange(samples*count)/samples
        # Illustrative PAM4-like numerical captures; not new simulator benchmarks.
        amplitude = 1.5+np.sin(2*np.pi*t/4)+.5*np.sin(2*np.pi*t/7)
        np.savetxt(output/(name+'.csv'), np.c_[t, amplitude], delimiter=',', header='time_ns,amplitude_V', comments='')
    for width in (1, 2):
        rows = []
        for segment in range(6):
            t = np.arange(64*width)/64
            rows.append(np.c_[np.full(len(t), segment), t, 1.5+np.sin(2*np.pi*(t+segment)/3)])
        np.savetxt(output/f'segments_{width}ui.txt', np.vstack(rows), delimiter='\t',
                   header='segment\ttime_ns\tamplitude_V', comments='')
    np.savetxt(output/'amplitude_only.txt', np.sin(np.arange(128)/12), header='amplitude_V', comments='')
    (output/'invalid.csv').write_text('time_ns,amplitude_V\n0,0\n0.1,not-a-number\n')


def smoke(output):
    import tkinter as tk
    from unittest.mock import patch
    from dual_tail_characterization.gui import PamApplication
    from dual_tail_characterization.numerical_channels import read_table, build_capture, STRUCTURES
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda kind, value, trace: errors.append(str(value))
    app = PamApplication(root)
    try:
        import time
        app.fields['n_symbols'].set('32')
        app.generate()
        deadline = time.monotonic()+60
        while app.controller.busy:
            root.update()
            if time.monotonic() > deadline:
                raise AssertionError('Existing generator timed out')
            time.sleep(.01)
        root.update()
        generated = app.controller.records[app.controller.selected_id]
        assert not generated.error, generated.error
        original_samples = generated.data.waveform.final.copy()
        app.open_two_channel()
        window = app.two_channel_window
        for key, filename in [('A', 'channel_a.csv'), ('B', 'channel_b.csv')]:
            window.open_import(key)
            dialog = next(w for w in window.winfo_children() if w.winfo_class() == 'Toplevel')
            with patch('dual_tail_characterization.two_channel_gui.filedialog.askopenfilename', return_value=str(output/filename)):
                dialog.choose()
            dialog.vars['time_unit'].set('ns')
            dialog.vars['structure'].set(STRUCTURES[0])
            dialog.vars['symbol_value'].set('1')
            dialog.commit()
        root.update()
        assert all(window.store.channels.values())
        original_b = window.store.channels['B']
        original_a = window.store.channels['A']
        window.open_import('A')
        dialog = next(w for w in window.winfo_children() if w.winfo_class() == 'Toplevel')
        with patch('dual_tail_characterization.two_channel_gui.filedialog.askopenfilename', return_value=str(output/'invalid.csv')):
            dialog.choose()
        dialog.vars['symbol_value'].set('1')
        dialog.vars['structure'].set(STRUCTURES[0])
        with patch('dual_tail_characterization.two_channel_gui.messagebox.showerror') as error:
            dialog.commit()
            assert error.called
        assert window.store.channels['A'] is original_a and window.store.channels['B'] is original_b
        dialog.destroy()
        for key in ('A', 'B'):
            window.views[key]['width'].set('2')
            window.redraw(key)
            window.views[key]['fig'].savefig(output/f'channel_{key}_continuous.png', dpi=140)
        raw = read_table(output/'segments_1ui.txt')
        capture = build_capture(raw, amplitude_column='amplitude_V', time_column='time_ns', segment_column='segment',
                                symbol_period_s=1e-9, time_unit='ns', structure=STRUCTURES[1])
        window.set_capture('A', capture)
        assert window.store.channels['B'] is original_b
        window.views['A']['fig'].savefig(output/'one_ui_unavailable.png', dpi=140)
        window.views['A']['width'].set('1')
        window.views['A']['segment'].set('3')
        window.redraw('A')
        assert len(window.views['A']['fig'].axes[0].lines[0].get_xdata()) == 64
        window.views['A']['fig'].savefig(output/'segmented_1ui.png', dpi=140)
        raw = read_table(output/'segments_2ui.txt')
        capture = build_capture(raw, amplitude_column='amplitude_V', time_column='time_ns', segment_column='segment',
                                symbol_period_s=1e-9, time_unit='ns', structure=STRUCTURES[2])
        window.set_capture('A', capture)
        window.views['A']['width'].set('2')
        window.redraw('A')
        window.views['A']['fig'].savefig(output/'segmented_2ui.png', dpi=140)
        window.set_capture('A', None)
        assert window.store.channels['B'] is original_b
        window.geometry('850x900')
        root.update()
        assert window.stacked
        window.geometry('1300x850')
        root.update()
        assert not window.stacked
        np.testing.assert_array_equal(generated.data.waveform.final, original_samples)
        root.update()
        assert not errors, errors
        report = dict(status='passed', real_Tk=True, preview_accept_both_channels=True,
                      replacement_and_clear_independent=True, segment_preview_separate=True,
                      one_UI_to_two_UI_unavailable=True, existing_application_constructed=True,
                      existing_generator_unchanged=True, responsive_layout_verified=True,
                      invalid_import_preserves_both_channels=True,
                      callback_errors=errors)
        (output/'gui_smoke.json').write_text(json.dumps(report, indent=2))
        print(json.dumps(report))
    finally:
        app.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, default=Path('runs/two_channel_import'))
    parser.add_argument('--gui-smoke', action='store_true')
    args = parser.parse_args()
    fixtures(args.output_dir)
    if args.gui_smoke:
        smoke(args.output_dir)
    print(args.output_dir.resolve())
