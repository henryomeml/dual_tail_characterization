from types import SimpleNamespace
import numpy as np
import pytest
from dual_tail_characterization.shared_endpoints import logistic_weight
from dual_tail_characterization.eye_width import crossing_in_segment
from dual_tail_characterization.timing_delay_fixture import (
    evaluate_realization,make_pair,interpolation_bounds,wrap_difference)


def source():
    endpoints=np.tile([0.,3.,1.,2.],24)
    grid=.5+np.arange((len(endpoints)-1)*128+1)/128
    i=np.minimum(np.floor(grid-.5).astype(int),len(endpoints)-2)
    values=endpoints[i]+(endpoints[i+1]-endpoints[i])*logistic_weight(grid-.5-i,20.)
    return SimpleNamespace(symbol_endpoint_values=endpoints,time=grid*1e-10,final=values,
        config=SimpleNamespace(symbol_period=1e-10,channel_bandwidth_hz=None,noise_std=0.),
        metadata={'effective_kappa':20.})


def test_pair_same_grid_true_positive_delay_and_no_source_mutation():
    w=source();original=w.final.copy()
    grid,a,b=make_pair(w,core_symbols=32,margin_symbols=8)
    np.testing.assert_array_equal(a,evaluate_realization(w,grid))
    np.testing.assert_array_equal(b,evaluate_realization(w,grid-.01))
    np.testing.assert_array_equal(w.final,original)
    select=(grid>=8.5)&(grid<=9.5)
    _,_,ra=crossing_in_segment(grid[select],a[select],1.5)
    _,_,rb=crossing_in_segment(grid[select],b[select],1.5)
    bound=interpolation_bounds(w,128)
    assert rb[0]>ra[0]
    assert rb[0]-ra[0]==pytest.approx(.01,abs=bound['boundary_shift_ui'])
    assert not np.array_equal(a,b)


def test_no_wraparound_or_clamped_end_extension():
    w=source()
    with pytest.raises(ValueError,match='outside'):
        evaluate_realization(w,[.49])
    with pytest.raises(ValueError,match='support'):
        make_pair(w,core_symbols=90,margin_symbols=8)
    changed=source();changed.final[200]+=.2
    with pytest.raises(ValueError,match='not represented'):
        make_pair(changed,core_symbols=32,margin_symbols=8)


def test_wrapped_difference_and_bound_refinement():
    assert wrap_difference(.005,.995)==pytest.approx(.01)
    assert wrap_difference(.995,.005)==pytest.approx(-.01)
    w=source()
    coarse=interpolation_bounds(w,128);fine=interpolation_bounds(w,256)
    assert fine['boundary_shift_ui']<coarse['boundary_shift_ui']/3
    assert coarse['boundary_shift_ui']<.01


def test_interval_indexing_selects_identical_source_vertices():
    times=np.r_[0.,np.cumsum(np.random.default_rng(123).uniform(.001,.02,1000))]
    for start,end in ((times[100],times[200]),(times[100]+1e-5,times[200]-1e-5),(.1,.7)):
        old=times[(times>start)&(times<end)]
        first=np.searchsorted(times,start,side='right');last=np.searchsorted(times,end,side='left')
        np.testing.assert_array_equal(old,times[first:last])


def test_adapter_private_buffer_preserves_readonly_import():
    from dual_tail_characterization.numerical_channels import Capture
    from dual_tail_characterization.channel_analysis import ImportedAdapter,ChannelSettings
    t=np.arange(129)/32*1e-10;v=np.sin(t/1e-10)
    v.flags.writeable=False;t.flags.writeable=False
    c=Capture('A','',None,'fixture.csv',('t','v'),'V','s','Continuous waveform',
              'Acquisition time base',1e-10,4,0.,t,v,((0,len(t)),),(0.,))
    adapter=ImportedAdapter(c,ChannelSettings())
    buffer=adapter.records[0]['values']
    assert buffer.flags.writeable and not v.flags.writeable
    assert not np.shares_memory(buffer,v)
    np.testing.assert_array_equal(buffer,v)
