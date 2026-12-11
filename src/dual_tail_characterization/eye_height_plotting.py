"""Read-only views of cached fixed-phase EH, never a measurement entry point."""


def plot_height(ax,record):
    result=record.eh_result
    if result is None:
        ax.text(.5,.5,'EH unavailable / stale: compute in the Eye Height tab',ha='center',transform=ax.transAxes);return
    colors={'prescribed':'tab:blue','empirical':'tab:orange','fitted':'tab:green'}
    shifts={'prescribed':-.18,'empirical':0,'fitted':.18}
    for kind in colors:
        rows=[r for r in result.rows if r['estimate_type']==kind and r['EH'] is not None]
        if rows:
            ax.vlines([r['eye_id']+shifts[kind] for r in rows],[r['lower_boundary'] for r in rows],[r['upper_boundary'] for r in rows],color=colors[kind],label=kind,lw=3)
            for r in rows:
                ax.plot(r['eye_id']+shifts[kind],r['lower_boundary'],'_',color=colors[kind])
                ax.plot(r['eye_id']+shifts[kind],r['upper_boundary'],'_',color=colors[kind])
                ax.annotate(f"{r['EH']:.4g}",(r['eye_id']+shifts[kind],r['y_center']),fontsize=8,rotation=90,ha='center',va='center')
    s=result.settings
    ax.set(xlabel='Eye ID (adjacent transmitted levels)',ylabel=f'Amplitude ({record.snapshot.config.amplitude_unit})',title=f'Fixed-phase signed EH · eye-boundary spans (not confidence intervals)\nClock phase {s.phase_ui:g} UI · α {s.alpha_lower:g}/{s.alpha_upper:g}')
    ax.set_xticks(sorted(set(r['eye_id'] for r in result.rows)))
    if ax.get_legend_handles_labels()[0]:ax.legend()
    ax.grid(alpha=.2)


def slice_coordinate(record,settings):
    if record.eh_result is None or settings.view not in ('1UI pattern','2UI eye'):return None
    s=record.eh_result.settings
    if record.data.waveform is None:
        x=s.phase_ui
    else:
        x=(1 if settings.view=='2UI eye' else 0)+s.phase_ui-.5-settings.display_phase
        # The one-UI transition view can show the next equivalent sampling slice.
        if settings.view=='1UI pattern' and x<0:x+=1
    return x


def overlay_height(ax,record,settings):
    if record.eh_result is None:
        ax.text(.02,.97,'EH unavailable / stale',va='top',transform=ax.transAxes,color='tab:orange');return
    result=record.eh_result;s=result.settings;x=slice_coordinate(record,settings)
    if not ax.get_xlim()[0]<=x<=ax.get_xlim()[1]:return
    ax.axvline(x,color='tab:cyan',lw=1.1,label='EH sampling slice')
    for row in result.rows:
        if row['estimate_type']!='empirical' or row['EH'] is None:continue
        ax.plot([x,x],[row['lower_boundary'],row['upper_boundary']],color='tab:cyan',lw=2,marker='_',markersize=10)
    ax.text(.02,.02,f'EH slice {x:g} displayed UI; clock phase {s.phase_ui:g} UI\nFull symbol-conditioned population; independent of display subset',transform=ax.transAxes,color='tab:cyan',fontsize=8)
