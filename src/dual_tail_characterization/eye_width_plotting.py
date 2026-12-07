"""Views of cached EW crossings and models; no analysis calls."""
import numpy as np
from scipy.special import ndtr
from .eye_width import eh_signature


def current_width(record):
    result=record.ew_result
    if result is None or result.eh_dependency!=eh_signature(record.eh_result) or (record.ew_settings is not None and result.settings!=record.ew_settings):return None
    return result


def plot_width(figure,record,eye=0):
    """Full/target-tail probabilities and counted class strips from cached results."""
    result=current_width(record)
    if result is None:
        ax=figure.add_subplot(111);ax.text(.5,.5,'EW unavailable / stale: compute in the Eye Width tab',ha='center',transform=ax.transAxes);return
    present=sorted(set(r['eye_id'] for r in result.rows))
    if eye not in present:eye=present[0]
    rows={r['estimate_type']:r for r in result.rows if r['eye_id']==eye}
    from .eye_width import crossing_classes
    classes=crossing_classes(result)
    reference=getattr(record,'ew_analytical_reference',None)
    if reference is None and getattr(record,'snapshot',None) is not None:
        from .ew_analytical import analytical_reference
        reference=analytical_reference(record.snapshot,result)
    axes=[]
    for col,side in enumerate(('left','right')):
        events=[e for e in result.crossings if e['eye_id']==eye and e['side']==side and e['acceptance_status']=='accepted']
        x=np.array([e['crossing_time_ui'] for e in events])
        alpha=getattr(result.settings,'alpha_'+side);key='ell_ui' if side=='left' else 'r_ui'
        boundaries=[rows.get(kind,{}).get(key) for kind in ('empirical','fitted')]
        fitted=[r for r in result.components if r['eye_id']==eye and r['side']==side and r['estimate_type']=='fitted']
        full=figure.add_subplot(3,2,col+1);zoom=figure.add_subplot(3,2,col+3,sharex=full);strip=figure.add_subplot(3,2,col+5,sharex=full)
        axes.append((full,zoom,strip))
        if len(x):
            limits=list(x)+[b for b in boundaries if b is not None]
            for c in fitted:limits.extend([c['mean_ui']-4*c['sigma_ui'],c['mean_ui']+4*c['sigma_ui']])
            lo,hi=min(limits),max(limits);pad=max((hi-lo)*.06,.002);lo-=pad;hi+=pad
            unique,counts=np.unique(x,return_counts=True)
            # Right-continuous ECDF: preserve jumps, including exact ties.
            xx=np.r_[lo,unique,hi];prob=np.r_[0,np.cumsum(counts)/len(x),1]
            if side=='left':prob=1-prob
            grid=np.linspace(lo,hi,2000)
            for ax in (full,zoom):
                ax.step(xx,prob,where='post',label='Empirical',color='tab:blue')
                if fitted:
                    fitprob=sum(c['weight']*ndtr((c['mean_ui']-grid)/c['sigma_ui'] if side=='left' else (grid-c['mean_ui'])/c['sigma_ui']) for c in fitted)
                    ax.plot(grid,fitprob,label='Fitted full mixture',color='tab:orange')
                ax.axhline(alpha,color='gray',ls=':',label=f'Tail target {alpha:g} ({100*alpha:g}%)')
            if reference:
                groups=[g for g in reference['classes'] if g['eye_id']==eye and g['edge']==side]
                boundary=next((b for b in reference['boundaries'] if b['eye_id']==eye and b['edge']==side and b['status']=='valid'),None)
                if boundary:
                    times=sorted({g['analytical_time_ui'] for g in groups})
                    mass=np.array([sum(g['weight'] for g in groups if g['analytical_time_ui']==t) for t in times])
                    rx=np.r_[lo,times,hi];rp=np.r_[0,np.cumsum(mass),1]
                    if side=='left':rp=1-rp
                    for ax in (full,zoom):ax.step(rx,rp,where='post',color='tab:green',ls=':',lw=1.8,label='Analytical timing reference with observed class weights')
                    for ax in (full,zoom,strip):ax.axvline(boundary['reference_boundary_ui'],color='tab:green',ls=':',label=f"analytical: {boundary['reference_boundary_ui']:.6f} UI")
            full.set_xlim(lo,hi)
        for ax in (full,zoom,strip):
            for kind,b,color,style in zip(('empirical','fitted'),boundaries,('tab:blue','tab:orange'),('--','-.')):
                if b is not None:ax.axvline(b,color=color,ls=style,lw=1,label=f'{kind}: {b:.6f} UI')
            ax.grid(alpha=.15)
        delta=boundaries[1]-boundaries[0] if all(b is not None for b in boundaries) else None
        full.set(title=f'{side.title()} edge: '+('survival 1-F' if side=='left' else 'CDF F'),ylabel='Probability',ylim=(-.03,1.03))
        full.legend(fontsize=6,loc='best')
        zoom.set(ylabel='Tail probability',ylim=(0,min(1,max(.03,3*alpha))))
        zoom.text(.02,.95,('Delta '+('ell' if side=='left' else 'r')+f' = {delta:+.6f} UI') if delta is not None else 'Boundary unavailable',va='top',transform=zoom.transAxes,fontsize=8)
        selected=[c for c in classes if c['eye_id']==eye and c['edge']==side]
        for i,c in enumerate(selected):
            times=[e['crossing_time_ui'] for e in events if e['start_level_id']==c['start_level_id'] and e['end_level_id']==c['end_level_id']]
            # Merge only visually indistinguishable strip positions for legible counts.
            # Probability curves and all numerical exports retain exact samples.
            if times:
                bins=np.round((np.asarray(times)-lo)/(hi-lo)*600).astype(int)
                ids,n=np.unique(bins,return_counts=True)
                u=np.array([np.mean(np.asarray(times)[bins==b]) for b in ids])
            else:u,n=np.array([]),np.array([])
            strip.scatter(u,np.full(len(u),i),s=12+10*np.sqrt(n),alpha=.65)
            for t,count in zip(u,n):
                if count>1:strip.annotate(str(count),(t,i),xytext=(2,4),textcoords='offset points',fontsize=6)
        strip.set_yticks(range(len(selected)),[f"{c['transition_class']} {c['direction']} (n={c['accepted_count']})" for c in selected],fontsize=6)
        strip.set(xlabel='Existing crossing time coordinate (UI)',ylabel='Ordered class',ylim=(-.7,max(.7,len(selected)-.3)))
        if not selected:strip.text(.5,.5,'No transmitted class labels',ha='center',transform=strip.transAxes)
    figure.suptitle(f'Eye {eye}: cached accepted crossings and fitted models; markers are reported quantiles\nStrip marker area increases with count; labels count crossings per display column',fontsize=9)
    figure.tight_layout(rect=(0,0,1,.92),h_pad=1)


def overlay_width(ax,record,settings):
    result=current_width(record)
    if result is None:return
    ax.axvline(result.settings.reference_phase_ui-settings.display_phase,color='tab:pink',lw=1,linestyle='--')
    for row in result.rows:
        if row['estimate_type']!='empirical' or row['EW_full_ui'] is None:continue
        y=row['amplitude_section'];left=row['ell_ui']-settings.display_phase;right=row['r_ui']-settings.display_phase
        ax.axhline(y,color='tab:pink',lw=.6,linestyle=':')
        ax.plot([left,right],[y,y],color='tab:pink',lw=2,marker='|',markersize=11)
    ax.text(.02,.08,'EW: empirical boundaries at fixed section; dashed fixed reference\nAccepted crossings only; see exclusions / EH closure in Eye Width',transform=ax.transAxes,color='tab:pink',fontsize=7)
