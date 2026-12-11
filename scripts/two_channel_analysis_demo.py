"""Reproduce Part 2 numerical equivalence, example exports and real Tk workflow."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import time
import numpy as np
from dual_tail_characterization.numerical_channels import read_table, build_capture, ChannelStore
from dual_tail_characterization.channel_analysis import AnalysisSession, ChannelSettings
from dual_tail_characterization.channel_comparison import export_comparison


def known_reference(output):
    from dual_tail_characterization.experiment_config import preset, ExperimentConfig
    from dual_tail_characterization.experiment_backend import generate_experiment
    raw=preset().to_dict();raw['base'].update(n_symbols=6144,samples_per_ui=32)
    for level in raw['levels']:level['sigma']=.02
    data=generate_experiment(ExperimentConfig.parse(raw));w=data.waveform
    path=output/'known_pam4.csv'
    np.savetxt(path,np.c_[w.time*1e9,w.final],delimiter=',',header='time_ns,amplitude_V',comments='')
    c=build_capture(read_table(path),amplitude_column='amplitude_V',time_column='time_ns',
                    name='Known imported PAM4',time_unit='ns',symbol_period_s=w.config.symbol_period)
    store=ChannelStore();session=AnalysisSession(store)
    store.replace('A',c)
    b=replace(c,name='Same samples expressed in mV',amplitude=c.amplitude*1000,amplitude_unit='mV')
    store.replace('B',b)
    session.configure('B',replace(ChannelSettings(),levels=(0,1000,2000,3000),amplitude_variance_floor=.01))
    session.analyze('A');session.analyze('B')
    assert session.current('A')['shared_phase']['status']=='converged'
    assert session.current('B')['shared_phase']['status']=='converged'
    exported=export_comparison(session,output/'known_exports')
    return str(exported)


def gui_smoke(output,part1):
    import tkinter as tk
    from dual_tail_characterization.gui import PamApplication
    from unittest.mock import patch
    root=tk.Tk();app=PamApplication(root);errors=[]
    root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
    try:
        app.open_two_channel();window=app.two_channel_window
        for key,filename in [('A','channel_a.csv'),('B','channel_b.csv')]:
            c=build_capture(read_table(part1/filename),amplitude_column='amplitude_V',time_column='time_ns',
                            time_unit='ns',name=f'Channel {key}',symbol_period_s=1e-9)
            window.set_capture(key,c)
        controls=window.analysis
        controls.start(('A','B'))
        deadline=time.monotonic()+120
        while controls.pending:
            root.update();time.sleep(.01)
            assert time.monotonic()<deadline,'GUI analysis timeout'
        controls.comparison();root.update()
        assert all(controls.session.current(k) for k in ('A','B'))
        assert controls.comparison_tables[0].get_children()
        # Small Part 1 illustrative signals may lack adequate tail populations; statuses must be explicit.
        for key in ('A','B'):
            window.views[key]['fig'].savefig(output/f'gui_{key}.png',dpi=140)
        with (patch('dual_tail_characterization.channel_analysis_gui.filedialog.askdirectory',return_value=str(output/'gui_exports')),
              patch('dual_tail_characterization.channel_analysis_gui.messagebox.showinfo') as info):
            controls.export()
            assert info.called
        old_b=controls.session.current('B')
        controls.session.configure('A',replace(controls.session.settings['A'],alpha_lower=.02))
        controls.refresh();window.redraw('A');root.update()
        assert controls.session.current('A') is None and controls.session.current('B') is old_b
        # Real failed B analysis does not block A; no modal errors or UI thread fitting.
        controls.session.configure('B',replace(controls.session.settings['B'],levels=(0,1)))
        controls.start(('A','B'))
        while controls.pending:
            root.update();time.sleep(.01)
            assert time.monotonic()<deadline
        assert controls.session.current('B')['status']=='failed'
        assert controls.session.current('A')['status']=='complete'
        controls.export_to(output/'one_valid_channel')
        assert not errors,errors
        report=dict(status='passed',analyze_both_independent=True,comparison_view=True,
                    GUI_export_button=True,stale_invalidation=True,failure_isolation=True,callback_errors=errors)
        (output/'gui_smoke.json').write_text(json.dumps(report,indent=2))
    finally:app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,default=Path('runs/two_channel_part2'))
    parser.add_argument('--gui-smoke',action='store_true')
    parser.add_argument('--delay-pair-only',action='store_true',help='Skip the previous V/mV example')
    parser.add_argument('--delay-pair-gui',action='store_true',help='Verify and save separate common-folding eye panels')
    args=parser.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    report={}
    if not args.delay_pair_only:
        report['known_reference_export']=known_reference(args.output_dir)
    from dual_tail_characterization.timing_delay_fixture import run_delay_example
    report['delay_pair']=run_delay_example(args.output_dir/'delay_0p01UI',gui_views=args.delay_pair_gui)
    if args.gui_smoke:gui_smoke(args.output_dir,Path('runs/two_channel_import'))
    (args.output_dir/'example_outputs.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
