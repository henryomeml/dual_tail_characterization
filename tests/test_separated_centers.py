from dataclasses import replace
import numpy as np
import pytest
from matplotlib.figure import Figure
from dual_tail_characterization.experiment_config import separated_centers_preset,SEPARATED_CENTER_SHIFTS
from dual_tail_characterization.lane_parameters import effective_parameters
from dual_tail_characterization.lane_connector import connector
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run,VIEWS
from dual_tail_characterization.shared_phase import refine_shared_phase,SharedPhaseSettings
from dual_tail_characterization.eye_timing import compute_eye_timing


def test_preset_only_changes_shifts_and_sign():
    final=separated_centers_preset();initial=separated_centers_preset(initial=True)
    assert final.config.seed==123 and final.config.n_symbols==16000 and final.config.samples_per_ui==128
    assert final.config.endpoint_sigmas==initial.config.endpoint_sigmas
    for a,b in zip(effective_parameters(final),effective_parameters(initial)):
        assert a['kappa']==b['kappa']==10
        assert abs(a['phase_shift'])<=.06
        assert a['phase_shift']==SEPARATED_CENTER_SHIFTS.get((a['start'],a['end']),0.)
        for key in ('mean_start','mean_end','sigma_start','sigma_end'):assert a[key]==b[key]
        assert connector(a['center'],a['kappa'],a['center'])==.5
        assert connector(0,a['kappa'],a['center'])==0 and connector(1,a['kappa'],a['center'])==1
    assert connector(.5,10,.47)>.5>connector(.5,10,.53)


@pytest.fixture(scope='module')
def controlled():
    from dual_tail_characterization.experiment_config import ExperimentConfig
    raw=separated_centers_preset().to_dict();raw['base'].update(n_symbols=4096,samples_per_ui=32)
    snap=ExperimentConfig.parse(raw)
    r=RunRecord('separated','token',snap,PlotSettings(time_bins_per_ui=32,max_traces=15),'unused','complete','test',data=generate_experiment(snap))
    sp=refine_shared_phase(r,SharedPhaseSettings(min_tail_observations=1))
    assert sp.status=='converged' and sp.center_eye_id==1
    r=replace(r,shared_phase_settings=sp.settings,shared_phase_result=sp)
    return replace(r,eye_timing_result=compute_eye_timing(r))


def test_geometry_overlays_use_exported_centers(controlled):
    r=controlled;timing=r.eye_timing_result;wave=r.data.waveform.final.copy()
    for display in (0,.073):
        fig=Figure();render_run(fig,r,replace(r.plot_settings,view='2UI eye',display_phase=display))
        ax=fig.axes[0]
        assert not any(line.get_color()=='tab:orange' for line in ax.lines)
        for row in timing.rows:
            line=next(line for line in ax.lines if line.get_label()==f"Eye {row['eye_id']} center")
            assert line.get_xdata()[0]==row['independent_center_ui']-display
        fig.clear()
    np.testing.assert_array_equal(wave,r.data.waveform.final)


def test_offset_plot_uses_cached_offsets(controlled):
    assert 'Eye Center Offsets' in VIEWS
    fig=Figure();render_run(fig,controlled,replace(controlled.plot_settings,view='Eye Center Offsets',display_phase=.4))
    points=[line for line in fig.axes[0].lines if line.get_marker()=='o']
    assert [line.get_ydata()[0] for line in points]==[row['timing_offset_ui'] for row in controlled.eye_timing_result.rows]
