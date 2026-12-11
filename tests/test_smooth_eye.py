from dataclasses import replace
import hashlib
import json
import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run
from dual_tail_characterization.run_controller import RunRecord,now
from dual_tail_characterization.smooth_eye import display_paths,sample_window,accumulate_coverage
from dual_tail_characterization.eyes import extract_eye,paired_eyes


def record(mode='shared_endpoints',noise_model='trace_offset'):
    raw=clear_preset(mode,2).to_dict();raw['base'].update(n_symbols=80,samples_per_ui=32)
    raw['noise_model']=noise_model
    if mode=='continuous_filter':raw['base'].update(channel_bandwidth_hz=5e9,noise_std=.02)
    if mode!='independent_lanes':raw['pattern']=dict(name='custom_square',low_dwell_ui=1,high_dwell_ui=1)
    snapshot=ExperimentConfig.parse(raw)
    if mode!='continuous_filter':
        draft=LaneDraft(snapshot);draft.rows[1].update(kappa=30,phase_shift=.05);draft.rows[2].update(kappa=8,phase_shift=-.04)
        snapshot=draft.apply()
    settings=PlotSettings(view='1UI pattern' if mode=='independent_lanes' else '2UI eye',eye_rendering='Smooth Eye',
        max_traces=12,time_bins_per_ui=16,amplitude_bins=40,lane_end=1,display_phase=0 if mode=='independent_lanes' else .073)
    return RunRecord('saved','token',snapshot,settings,'unused','complete',now(),now(),generate_experiment(snapshot))


def figure():
    f=Figure(figsize=(4,3),dpi=80);FigureCanvasAgg(f);return f


def crossings(segments):
    # Test-only numerical diagnostic, never a rendered-pixel measurement.
    result=[]
    for row in segments:
        idx=np.flatnonzero((row[:-1]-.5)*(row[1:]-.5)<0)
        result.extend((i+(.5-row[i])/(row[i+1]-row[i]))/(len(row)-1) for i in idx)
    return np.asarray(result)


def test_display_modes_leave_sources_analysis_and_counts_unchanged(monkeypatch):
    r=record();f=figure();tables=r.data.tables
    source=r.data.waveform.final.copy();segments=r.data.arrays['segments'].copy()
    quantiles=np.quantile(segments,[.001,.5,.999],axis=0);cross=crossings(segments)
    import dual_tail_characterization.experiment_backend as backend
    monkeypatch.setattr(backend,'generate_experiment',lambda *a,**k:pytest.fail('renderer regenerated data'))
    results=[]
    for mode,ss in [('Raw Counts',2),('Smooth Eye',2),('Smooth Eye',4)]:
        results.append(render_run(f,r,replace(r.plot_settings,eye_rendering=mode,supersampling=ss)))
    for result in results[1:]:
        for key in results[0]:np.testing.assert_array_equal(result[key],results[0][key])
    np.testing.assert_array_equal(source,r.data.waveform.final)
    np.testing.assert_array_equal(segments,r.data.arrays['segments'])
    np.testing.assert_array_equal(quantiles,np.quantile(r.data.arrays['segments'],[.001,.5,.999],axis=0))
    np.testing.assert_array_equal(cross,crossings(r.data.arrays['segments']))
    assert tables is r.data.tables
    # Rendering leaves the measurement availability statuses unchanged.
    assert any('BER / SER' in str(row) for table in tables for row in table.rows)


def test_histogram_cache_and_distinct_colorbars(monkeypatch):
    import dual_tail_characterization.experiment_plotting as plotting
    r=record();f=figure();original=plotting.raw_eye_histogram;calls=[]
    def wrapped(*args):calls.append(True);return original(*args)
    monkeypatch.setattr(plotting,'raw_eye_histogram',wrapped)
    raw=render_run(f,r,replace(r.plot_settings,eye_rendering='Raw Counts'))
    assert f.axes[0].images[0].get_interpolation()=='nearest'
    assert 'Sample count' in f.axes[1].get_ylabel()
    smooth=render_run(f,r)
    assert len(calls)==1 and raw['counts'] is smooth['counts']
    assert f.axes[1].get_ylabel()=='Relative display intensity'
    assert f._eye_render_metadata['displayed_traces']==12
    assert f._eye_render_metadata['eligible_traces']>12
    assert f._eye_render_metadata['exact_connector_traces']==12
    render_run(f,r)
    assert f._eye_render_metadata['coverage_cached'] is True
    assert f._eye_render_metadata['coverage_seconds']==0

@pytest.mark.parametrize('mode',['shared_endpoints','history_endpoints'])
def test_exact_consecutive_lanes_and_fractional_display_alignment(mode):
    r=record(mode);meta=dict(exact_connector_traces=0,saved_sample_traces=0)
    x,y=next(display_paths(r,2,r.plot_settings,[0],100,2,meta))
    w=r.data.waveform;eye=extract_eye(w,2,phase_ui=r.plot_settings.display_phase)
    start=eye.source_start_indices[0]/32
    assert w.symbol_indices[0]==1
    for segment,center in [(0,.46),(1,.55)]:
        midpoint=segment+center-start
        point=np.argmin(np.abs(x-midpoint))
        assert x[point]==pytest.approx(midpoint,abs=1e-13)
        assert y[point]==pytest.approx((w.symbol_endpoint_values[segment]+w.symbol_endpoint_values[segment+1])/2,abs=1e-12)
    one,two=paired_eyes(w,r.plot_settings.display_phase)
    np.testing.assert_array_equal(one.traces,two.traces[:,:33])
    assert meta['exact_connector_traces']==1


def test_filtered_and_sample_noisy_fallback_preserves_all_vertices():
    for r,length in [(record('continuous_filter'),2),(record('independent_lanes','sample_independent'),1)]:
        meta=dict(exact_connector_traces=0,saved_sample_traces=0)
        x,y=next(display_paths(r,length,r.plot_settings,[0],100,4,meta))
        assert meta['saved_sample_traces']==1 and meta['exact_connector_traces']==0
        if r.data.waveform is not None:
            w=r.data.waveform;eye=extract_eye(w,length,phase_ui=r.plot_settings.display_phase)
            expected_x,expected_y=sample_window(w,eye.source_start_indices[0],length)
            np.testing.assert_array_equal(x,expected_x);np.testing.assert_array_equal(y,expected_y)
            np.testing.assert_allclose(np.interp(eye.relative_time_ui,x,y),eye.traces[0],atol=1e-14)
        else:np.testing.assert_array_equal(y,r.data.arrays['segments'][0])


def test_modified_shared_curve_cannot_be_replaced_by_clean_connector():
    r=record();w=r.data.waveform;changed=w.final.copy();changed[16]+=.2
    w.final=changed;w.noiseless=changed.copy()
    metadata=dict(exact_connector_traces=0,saved_sample_traces=0)
    x,y=next(display_paths(r,2,r.plot_settings,[0],100,4,metadata))
    assert metadata['saved_sample_traces']==1
    start=extract_eye(w,2,phase_ui=r.plot_settings.display_phase).source_start_indices[0]
    point=np.argmin(np.abs(x-(16-start)/32))
    assert y[point]==changed[16]


def test_linear_accumulation_and_pixel_linewidth():
    path=[(np.array([0.,1.]),np.array([.2,.8]))]
    a=accumulate_coverage(path,1,(0,1),160,100,2)
    b=accumulate_coverage(path*2,1,(0,1),160,100,2)
    np.testing.assert_allclose(b,2*a,atol=1e-6)
    four=accumulate_coverage(path,1,(0,1),160,100,4)
    assert four.sum()==pytest.approx(a.sum(),rel=.03)
    assert a.shape==four.shape==(100,160)
    for value in (0,3,True,2.0):
        with pytest.raises(ValueError):PlotSettings(supersampling=value)


def test_export_selected_source_and_separate_renderings(tmp_path):
    from dual_tail_characterization.experiment_export import export_run
    from PIL import Image
    r=replace(record(),output_directory=str(tmp_path),plot_settings=replace(record().plot_settings,supersampling=4))
    before=r.snapshot.snapshot_json;source=r.data.waveform.final.copy();tables=r.data.tables
    export_run(r)
    metadata=json.loads((tmp_path/'rendering_summary.json').read_text())
    for length in (1,2):
        assert (tmp_path/f'eye_{length}ui_smooth.png').exists()
        assert (tmp_path/f'eye_{length}ui_raw_counts.png').exists()
        item=metadata[f'eye_{length}ui_smooth.png']
        assert item['supersampling']==4 and item['displayed_traces']==12
        assert item['display_phase_ui']==.073 and item['run_id']=='saved'
        assert not (tmp_path/f'eye_{length}ui_smooth.npz').exists()
    with Image.open(tmp_path/'eye_2ui_smooth.png') as image:
        embedded=json.loads(image.info['Description'])
        assert embedded['supersampling']==4
    assert (tmp_path/'eye_2ui_counts.npz').exists() # original numerical export
    with np.load(tmp_path/'selected_view_raw_counts.npz') as a,np.load(tmp_path/'eye_2ui_raw_counts.npz') as b:
        for key in a:np.testing.assert_array_equal(a[key],b[key])
    assert json.loads((tmp_path/'gui_config.json').read_text())==json.loads(before)
    assert tables is r.data.tables
    np.testing.assert_array_equal(source,r.data.waveform.final)


def test_bounded_coverage_matches_full_linear_image_sum():
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.path import Path
    from matplotlib.transforms import Affine2D
    paths=[(np.linspace(0,1,80),np.linspace(.1,.9,80)),(np.array([0,.49,.5,.51,1]),np.array([.8,.8,.1,.8,.8])),(np.array([0,1]),np.array([.2,.2]))]
    width,height,s=120,80,4
    renderer=RendererAgg(width*s,height*s,72);gc=renderer.new_gc()
    gc.set_foreground((1.,1.,1.,1.));gc.set_antialiased(True);gc.set_linewidth(s);gc.set_capstyle('round');gc.set_joinstyle('round')
    total=np.zeros((height*s,width*s),dtype=np.float32)
    transform=Affine2D().scale(width*s,height*s)
    for x,y in paths:
        renderer.clear();renderer.draw_path(gc,Path(np.column_stack((x,y))),transform)
        np.add(total,np.asarray(renderer.buffer_rgba())[:,:,3],out=total)
    expected=(total.reshape(height,s,width,s).mean(axis=(1,3))/255.)[::-1]
    actual=accumulate_coverage(paths,1,(0,1),width,height,s)
    np.testing.assert_array_equal(actual,expected)
