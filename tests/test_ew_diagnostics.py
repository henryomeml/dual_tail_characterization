import json
from types import SimpleNamespace
import numpy as np
import pytest
from matplotlib.figure import Figure
from dual_tail_characterization.eye_width import EWResult,EWSettings,crossing_classes,width_tables
from dual_tail_characterization.eye_width_plotting import plot_width


def fixture_result():
    events=[]
    for side,offset in [('left',0),('right',1)]:
        for a,b,t,status,reason in [(0,3,.5,'accepted','ok'),(0,3,.5,'accepted','ok'),(3,0,.7,'accepted','ok'),(3,0,None,'missing','no crossing'),(0,3,None,'ambiguous','multiple crossings')]:
            events.append(dict(eye_id=0,side=side,start_level_id=a,end_level_id=b,crossing_time_ui=t+offset if t is not None else None,acceptance_status=status,reason=reason))
    rows=tuple(dict(eye_id=0,estimate_type=kind,ell_ui=l,r_ui=r) for kind,l,r in [('empirical',.696,1.5),('fitted',.8,1.4)])
    components=tuple(dict(eye_id=0,side=side,estimate_type='fitted',weight=1,mean_ui=mu,sigma_ui=.1) for side,mu in [('left',.6),('right',1.6)])
    return EWResult(EWSettings(alpha_left=.02,alpha_right=.03),rows,tuple(events),components=components)


def test_classes_counts_reasons_direction_and_edge_denominator():
    result=fixture_result();rows=crossing_classes(result)
    assert len(rows)==4
    for edge in ['left','right']:
        group=[r for r in rows if r['edge']==edge]
        assert sum(r['eligible_count'] for r in group)==5
        assert sum(r['accepted_count'] for r in group)==3
        assert sum(r['accepted_share'] for r in group)==pytest.approx(1)
        rising=next(r for r in group if r['direction']=='rising')
        assert rising['accepted_share']==pytest.approx(2/3)
        assert json.loads(rising['excluded_by_reason'])=={'multiple crossings':1}
        assert rising['crossing_min_ui']==rising['crossing_max_ui']
    assert 'EW_Crossing_Classes' in [t.sheet_name for t in width_tables(result)]


def test_render_cached_models_ties_boundaries_and_no_mutation():
    result=fixture_result();before=repr(result)
    record=SimpleNamespace(ew_result=result,ew_settings=result.settings,eh_result=None)
    figure=Figure(figsize=(13,10));plot_width(figure,record)
    assert repr(result)==before
    for col,side,key,alpha in [(0,'left','ell_ui',.02),(1,'right','r_ui',.03)]:
        full,zoom,strip=figure.axes[col*3:col*3+3]
        assert full.get_xlim()==zoom.get_xlim()==strip.get_xlim()
        empirical=next(l for l in full.lines if l.get_label()=='Empirical')
        assert empirical.get_drawstyle()=='steps-post'
        # Two equal times create one jump of 2/3, not two smoothed points.
        assert max(abs(np.diff(empirical.get_ydata())))==pytest.approx(2/3)
        for ax in [full,zoom,strip]:
            lines={l.get_label().split(':')[0]:l for l in ax.lines if l.get_label().startswith(('empirical:','fitted:'))}
            for row in result.rows:assert lines[row['estimate_type']].get_xdata()[0]==row[key]
        target=next(l for l in full.lines if l.get_label().startswith('Tail target'))
        assert target.get_ydata()[0]==alpha
