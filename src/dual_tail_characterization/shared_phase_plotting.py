"""Cached refinement views; no measurement or generation on redraw."""

def current_shared_phase(record):
    result=getattr(record,'shared_phase_result',None)
    return result if result is not None and result.settings==record.shared_phase_settings else None


def plot_shared_phase(figure,record):
    result=current_shared_phase(record)
    if result is None or not result.iterations:
        ax=figure.add_subplot(111);message='Shared phase unavailable / stale: refine the selected saved run' if result is None else f'Shared phase: {result.status}\n{result.reason}';ax.text(.5,.5,message,ha='center',wrap=True,transform=ax.transAxes);return
    phase=figure.add_subplot(211);height=figure.add_subplot(212,sharex=phase)
    rows=result.iterations;x=[r['iteration'] for r in rows]
    phase.plot(x,[r['phase_ui'] for r in rows],marker='o',label='Evaluated shared phase')
    phase.plot(x,[r['candidate_phase_ui'] for r in rows],marker='x',ls=':',label='Fresh timing midpoint')
    phase.set(ylabel='Common clock phase (UI)');phase.legend(fontsize=8);phase.grid(alpha=.2)
    height.plot(x,[r['EH'] for r in rows],marker='o',label=f'Retained center eye {result.center_eye_id}')
    values=[r['EH'] for r in rows if r['EH'] is not None]
    if values:
        lo,hi=min(values),max(values);pad=max((hi-lo)*.2,max(abs(lo),abs(hi))*1e-5,1e-6)
        height.set_ylim(lo-pad,hi+pad)
        if lo<=0<=hi:height.axhline(0,color='gray',lw=.7)
    height.set_xticks(x)
    height.set(xlabel='Midpoint update index',ylabel=f'Signed EH ({record.snapshot.config.amplitude_unit})');height.legend(fontsize=8);height.grid(alpha=.2)
    figure.suptitle(f'Shared phase: {result.status}; retained eye {result.center_eye_id}; final minimum {result.final_min_eye_id}\nFinal fresh midpoint residual: {result.final_midpoint_residual_ui} UI',fontsize=10)
    figure.tight_layout(rect=(0,0,1,.9))


def overlay_shared_phase(ax,record,settings):
    result=current_shared_phase(record)
    if result is None:return
    ax.axvline(result.initial_phase_ui-settings.display_phase,color='tab:cyan',ls='--',lw=1.4,label='Shared phase: initial')
    if result.final_phase_ui is not None:
        ax.axvline(result.final_phase_ui-settings.display_phase,color='tab:purple',ls='-.',lw=1.4,label='Shared phase: '+('final' if result.status=='converged' else 'last unconverged'))
    ax.legend(fontsize=7,loc='lower left')
    from .eye_timing import current_eye_timing
    timing=current_eye_timing(record)
    if timing:
        for row in timing.rows:
            center=row['independent_center_ui']
            if center is None:continue
            color=f"C{row['eye_id']%10}"
            y=row['decision_amplitude'];offset=settings.display_phase
            ax.hlines(y,row['ell_ui']-offset,row['r_ui']-offset,color=color,lw=2)
            ax.plot([row['ell_ui']-offset,row['r_ui']-offset],[y,y],ls='none',marker='|',color=color,ms=9)
            ax.axvline(center-offset,color=color,ls=':',lw=1,label=f"Eye {row['eye_id']} center")
            ax.annotate(f"Eye {row['eye_id']}",(center-offset,y),xytext=(5,5),textcoords='offset points',fontsize=7,color=color)
        ax.legend(fontsize=7,loc='lower left')


def plot_center_offsets(figure,record):
    from .eye_timing import current_eye_timing
    timing=current_eye_timing(record);ax=figure.add_subplot(111)
    if timing is None:
        ax.text(.5,.5,'Compute eye timing geometry for the selected run',ha='center',transform=ax.transAxes);return
    ax.axhline(0,color='black',ls='--',lw=1,label='Shared phase (zero offset)')
    for row in timing.rows:
        value=row['timing_offset_ui'];eye=row['eye_id']
        if value is None:continue
        ax.vlines(eye,0,value,color=f'C{eye%10}',lw=2)
        ax.plot(eye,value,marker='o',color=f'C{eye%10}')
        ax.annotate(f'{value:+.6f} UI',(eye,value),xytext=(8,8 if value>=0 else -16),textcoords='offset points',fontsize=10)
    ax.set(xticks=[r['eye_id'] for r in timing.rows],xlabel='Eye ID',ylabel='Timing offset from shared phase (UI)',
        title=f'Independent centers at fixed Task 1 amplitudes\nShared phase {timing.task1_provenance["shared_phase_ui"]:.8f} UI; spread {timing.center_spread_ui:.8f} UI' if timing.center_spread_ui is not None else 'Independent centers; complete-device spread unavailable')
    ax.margins(x=.4,y=.3);ax.grid(alpha=.2);ax.legend(loc='best',fontsize=9);figure.tight_layout()
