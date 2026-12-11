import numpy as np
import pytest
from dual_tail_characterization.experiment_config import preset, ExperimentConfig
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.lane_parameters import LaneDraft, update_shared_levels, independent_copy
from dual_tail_characterization.experiment_plotting import PlotSettings, render_run
from dual_tail_characterization.run_controller import RunRecord, now
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

@pytest.mark.parametrize("n",[2,3,8])
@pytest.mark.parametrize("mode",["shared_endpoints","history_endpoints","continuous_filter","independent_lanes"])
def test_pam_n_generation_and_plot(n,mode):
    raw=preset(mode,n).to_dict();raw["base"].update(n_symbols=128,samples_per_ui=32)
    snapshot=ExperimentConfig.parse(raw);data=generate_experiment(snapshot)
    assert len(snapshot.to_dict()["lanes"])==n*n
    assert np.all(np.isfinite(data.arrays["segments"]))
    settings=PlotSettings(lane_end=n-1,time_bins_per_ui=16,view="1UI pattern" if mode=="independent_lanes" else "2UI eye")
    record=RunRecord("test","test",snapshot,settings,"unused","complete",now(),now(),data)
    figure=Figure();FigureCanvasAgg(figure);result=render_run(figure,record)
    assert result["counts"].sum()>0

def test_shared_edit_keeps_connectors_and_reuse():
    raw=preset("shared_endpoints",2).to_dict();raw["base"].update(n_symbols=100,samples_per_ui=32)
    draft=LaneDraft(ExperimentConfig.parse(raw));draft.rows[1].update(kappa=12,phase_shift=.04)
    before=draft.apply()
    after=update_shared_levels(before,{0:{"mean":-.2,"sigma":.03},1:{"mean":1.2,"sigma":.07}})
    assert after.config.levels==(-.2,1.2)
    assert after.to_dict()["lane_overrides"][1]["kappa"]==12
    assert after.to_dict()["lane_overrides"][1]["sigma_start"]==.03
    assert before.config.levels==(0.,1.)
    waveform=generate_experiment(after).waveform
    np.testing.assert_array_equal(waveform.final[::32],waveform.symbol_endpoint_values)
    with pytest.raises(ValueError):update_shared_levels(after,{0:{"sigma":-1}})

def test_independent_copy_allows_lane_specific_means_and_sigmas():
    original=preset("shared_endpoints",2)
    draft=LaneDraft(independent_copy(original))
    draft.rows[1].update(mean_start=-.1,mean_end=1.1,sigma_start=.025,sigma_end=.08)
    result=draft.apply();data=generate_experiment(result)
    assert data.waveform is None
    assert result.to_dict()["lane_overrides"][0]["mean_start"]==0
    assert result.to_dict()["lane_overrides"][1]["sigma_end"]==.08
    assert original.mode=="shared_endpoints"

def test_alternating_nrz():
    raw=preset("shared_endpoints",2).to_dict()
    raw["base"].update(symbol_mode="explicit",sequence=[0,1]*40,n_symbols=80,samples_per_ui=32)
    raw["levels"][0]["sigma"]=0;raw["levels"][1]["sigma"]=0
    data=generate_experiment(ExperimentConfig.parse(raw))
    np.testing.assert_array_equal(data.waveform.symbol_indices,[0,1]*40)
    np.testing.assert_array_equal(data.waveform.symbol_endpoint_values,[0,1]*40)


@pytest.mark.parametrize("n",[2,4,8])
@pytest.mark.parametrize("mode",["shared_endpoints","history_endpoints","independent_lanes"])
def test_clear_gui_preset_defaults(n,mode):
    from dual_tail_characterization.experiment_config import clear_preset
    from dual_tail_characterization.lane_parameters import effective_parameters
    snapshot=clear_preset(mode,n)
    assert all(row["sigma"]==.02 for row in snapshot.to_dict()["levels"])
    assert all(row["sigma"]==.02 and row["kappa"]==10 for row in snapshot.to_dict()["lanes"])
    assert all(row["kappa"]==10 for row in effective_parameters(snapshot))
    if mode!="independent_lanes":assert snapshot.config.shared_kappa==10
    # Loading a saved customized snapshot must not reset its values.
    raw=snapshot.to_dict();raw["levels"][0]["sigma"]=.12
    assert ExperimentConfig.parse(raw).to_dict()["levels"][0]["sigma"]==.12


def test_clear_gui_defaults_preserve_original_benchmark():
    from dual_tail_characterization.experiment_config import clear_preset
    from dual_tail_characterization.lane_benchmark import original_lane_records
    original=preset("independent_lanes")
    clear_preset("independent_lanes")
    assert [{k:r[k] for k in ("start","end","mean_start","mean_end","sigma")} for r in original.to_dict()["lanes"]]==original_lane_records()
