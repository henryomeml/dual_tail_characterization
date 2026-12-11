"""Dual-tail drawing geometry derived only from cached empirical Tasks 1/2.

Straight diamond edges are visual guides, never probability contours or masks.
Numerical coordinates stay in the unwrapped common clock; projection is separate.
"""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from matplotlib import patheffects
from matplotlib.lines import Line2D
from .eye_timing import current_eye_timing
from .shared_phase_plotting import current_shared_phase

# One point-based annotation configuration shared by GUI and export renderers.
SCHEMATIC_ANNOTATIONS = {
    'upper': dict(xytext=(6, 3), ha='left', va='bottom'),
    'lower': dict(xytext=(-6, -3), ha='right', va='top'),
    'timing': dict(xytext=(0, -12), ha='center', va='top'),
    'eye_id': dict(xytext=(9, 5)),
}
SCHEMATIC_SIZE_INCHES = (7.5, 5.8)

CAPTION=('Dual-tail eye-opening overlay. Empirical full-population NumPy linear quantiles at the converged shared phase. '
         'Displayed phase equals common-clock coordinate minus display phase. '
         'Each vertical diagonal equals the signed positive EH; each horizontal diagonal equals the available symmetric shared-axis width. '
         'Separate vertical-bar markers show the full timing boundaries. Straight connecting lines are visual guides, '
         'not measured probability contours or pass/fail masks. Drawing candidates for final filing-format review; '
         'black-and-white export alone does not establish filing compliance.')
MIXTURE_NOTE=('Separate fitted-mixture calculation note: weights w_k describe the full selected level or edge population and sum to one; '
              'they are not renormalized to an inward-tail subset. An upper-tail boundary satisfies sum_k w_k[1-F_k(b_minus)] = alpha_minus; '
              'a lower-tail boundary satisfies sum_k w_k F_k(b_plus) = alpha_plus. In the validated drawing example, all selected targets are 0.01. '
              'These statements clarify the existing full-mixture calculation and do not change its mathematics. '
              'The diamond drawing uses empirical boundaries; a separate supplied-mixture formula check is not validation of a pooled fitted waveform EW.')


def overlay_geometry(record):
    sp=current_shared_phase(record);timing=current_eye_timing(record)
    base=dict(run_id=record.run_id,status='unavailable',estimator='empirical',quantile_convention='NumPy linear / Hyndman-Fan type 7',
        coordinate='unwrapped common clock (UI); no display offset',amplitude_unit=record.snapshot.config.amplitude_unit,
        caption=CAPTION,eyes=[])
    if sp is None or sp.status!='converged' or timing is None:
        base['reason']=(f'Shared phase {sp.status}: {sp.reason}' if sp is not None and sp.status!='converged'
            else 'Refine shared phase and compute current eye timing geometry for the selected saved run');return base
    base.update(status='available',shared_phase_ui=sp.final_phase_ui,task1_signature=timing.task1_signature,
        source_signature=timing.waveform_signature,tails={k:getattr(sp.settings,k) for k in ('alpha_lower','alpha_upper','alpha_left','alpha_right')})
    amplitudes={r['eye_id']:r for r in sp.eyes if r['stage']=='final'}
    for row in timing.rows:
        eye=row['eye_id'];amplitude=amplitudes.get(eye,{})
        lo,hi=amplitude.get('lower_boundary'),amplitude.get('upper_boundary');y=amplitude.get('y_center')
        ell,r=row['ell_ui'],row['r_ui'];ts=sp.final_phase_ui
        values=dict(eye_id=eye,a_lower=lo,a_upper=hi,y_midpoint=y,ell_ui=ell,r_ui=r,shared_phase_ui=ts,
            signed_EH=amplitude.get('EH'),full_width_ui=row['full_width_ui'],available_symmetric_width_ui=row['available_symmetric_width_ui'],
            H_ui=None,vertices=[],full_width_markers=[],status='unavailable',
            amplitude_tail_support=amplitude.get('tail_support_status'),left_quality=row.get('left_quality_status'),right_quality=row.get('right_quality_status'))
        for key in ('lower_sample_count','upper_sample_count','lower_N_alpha','upper_N_alpha'):
            values[key]=amplitude.get(key)
        for key in ('left_eligible','right_eligible','left_accepted','right_accepted','left_N_alpha','right_N_alpha','left_excluded','right_excluded'):
            values[key]=row.get(key)
        finite=all(v is not None and np.isfinite(v) for v in (lo,hi,y,ell,r,amplitude.get('EH')))
        if not finite:values['status']='missing_valid_boundaries'
        elif hi<=lo or amplitude['EH']<=0:values['status']='amplitude_closed'
        elif r<=ell:values['status']='timing_closed'
        elif not ell<ts<r:values['status']='shared_phase_outside_timing_opening'
        elif amplitude.get('tail_support_status')!='supported' or any(row.get(side+'_quality_status')!='valid' for side in ('left','right')):values['status']='insufficient_population_support_or_exclusions'
        elif not (amplitude.get('status')=='available' and row.get('status')=='available' and np.isclose(amplitude['EH'],hi-lo,rtol=0,atol=1e-13) and np.isclose(y,(lo+hi)/2,rtol=0,atol=1e-13) and row.get('decision_amplitude')==y):values['status']='inconsistent_or_invalid_source_geometry'
        else:
            h=min(ts-ell,r-ts)
            values.update(status='open',H_ui=h,
                vertices=[dict(vertex=name,time_ui=float(t),amplitude=float(a)) for name,t,a in [('lower',ts,lo),('right',ts+h,y),('upper',ts,hi),('left',ts-h,y)]],
                full_width_markers=[dict(edge='left',time_ui=ell,amplitude=y),dict(edge='right',time_ui=r,amplitude=y)])
        base['eyes'].append(values)
    return base


def project_geometry(geometry,display_phase):
    if not np.isfinite(display_phase):raise ValueError('Display phase must be finite')
    result=deepcopy(geometry);result['display_phase_ui']=float(display_phase)
    if 'shared_phase_ui' in result:result['shared_phase_display_ui']=result['shared_phase_ui']-display_phase
    for row in result['eyes']:
        for point in row['vertices']+row['full_width_markers']:point['display_time_ui']=point['time_ui']-display_phase
    return result


def render_overlay(figure,record,settings,*,schematic=False,figure_number=None):
    from .experiment_plotting import eye_data,raw_eye_histogram
    geometry=overlay_geometry(record);display=project_geometry(geometry,settings.display_phase)
    figure.clear();figure.set_facecolor('white');ax=figure.add_subplot(111);ax.set_facecolor('white')
    figure.subplots_adjust(left=.115,right=.96,bottom=.255,top=.82)
    title='Dual-tail eye-opening overlay'+(' - line schematic' if schematic else '')
    if figure_number is not None:title=f'Fig. {figure_number}. '+title
    figure.text(.115,.965,title,fontsize=14,va='top')
    tails=geometry.get('tails',{})
    label='Empirical linear quantiles; all four tails = 0.01' if tails and all(v==.01 for v in tails.values()) else 'Empirical linear quantiles; '+', '.join(f'{k}={v:g}' for k,v in tails.items())
    figure.text(.115,.9,label,fontsize=10.5,va='top')
    figure._dual_tail_geometry=display
    if geometry['status']!='available':
        ax.text(.5,.5,geometry.get('reason','unavailable'),ha='center',va='center',wrap=True,transform=ax.transAxes);return {}
    w=record.data.waveform
    if settings.amplitude_min is None:
        lo,hi=float(np.min(w.final)),float(np.max(w.final));pad=.04*max(hi-lo,1e-12);limits=(lo-pad,hi+pad)
    else:limits=(settings.amplitude_min,settings.amplitude_max)
    arrays={}
    if not schematic:
        from matplotlib.colors import LogNorm,Normalize
        relative,traces,_=eye_data(record,2,settings)
        counts,xedges,yedges=raw_eye_histogram(traces,relative,limits,settings)
        norm=LogNorm(vmin=1,vmax=max(2,int(counts.max()))) if settings.normalization=='log' else Normalize(vmin=0,vmax=max(1,int(counts.max())))
        ax.imshow(np.ma.masked_equal(counts.T,0),origin='lower',extent=(xedges[0],xedges[-1],yedges[0],yedges[-1]),
            aspect='auto',cmap='Greys',norm=norm,interpolation='nearest',resample=False,zorder=0)
        arrays=dict(counts=counts,time_edges_ui=xedges,amplitude_edges=yedges)
    # White halo protects the black vector lines without changing the histogram.
    halo=[patheffects.Stroke(linewidth=3.5,foreground='white'),patheffects.Normal()]
    shared=ax.axvline(display['shared_phase_display_ui'],color='black',ls=':',lw=1.3,zorder=3,label='Shared phase')
    if not schematic:shared.set_path_effects(halo)
    for index,(source,row) in enumerate(zip(geometry['eyes'],display['eyes'])):
        eye=row['eye_id']
        if row['status']!='open':
            ypos=row['y_midpoint'] if row['y_midpoint'] is not None else limits[0]+(index+1)*(limits[1]-limits[0])/(len(display['eyes'])+1)
            ax.text(.06,ypos,f'Eye {eye}: {row["status"]}',fontsize=9,color='black',bbox=dict(facecolor='white',edgecolor='none',pad=2));continue
        points=row['vertices'];times=[v['display_time_ui'] for v in points];amps=[v['amplitude'] for v in points]
        line,=ax.plot(times+[times[0]],amps+[amps[0]],color='black',lw=1.6,ls=('-', '--', '-.')[index%3],zorder=4,label=f'Eye {eye} guide')
        line.set_gid(f'diamond_eye_{eye}')
        if not schematic:line.set_path_effects(halo)
        ax.plot(times,amps,ls='none',marker='o',ms=3.2,mfc='white',mec='black',mew=.9,zorder=5)
        for marker in row['full_width_markers']:
            mark,=ax.plot([marker['display_time_ui']],[marker['amplitude']],marker='|',color='black',ms=11,mew=1.7,ls='none',zorder=6)
            mark.set_gid(f'full_{marker["edge"]}_eye_{eye}')
            if not schematic:mark.set_path_effects(halo)
            if schematic:
                left_boundary=marker['edge']=='left'
                label=rf'$\ell_{{{eye}}}$' if left_boundary else rf'$r_{{{eye}}}$'
                annotation=ax.annotate(label,(marker['display_time_ui'],marker['amplitude']),
                    textcoords='offset points',fontsize=11,**SCHEMATIC_ANNOTATIONS['timing'])
                # Render math glyph outlines consistently; avoid Agg subscript clipping.
                annotation.set_path_effects([patheffects.Normal()])
        right=row['full_width_markers'][1]['display_time_ui']
        ax.annotate(f'Eye {eye}',(right,row['y_midpoint']),textcoords='offset points',fontsize=10.5,
            **SCHEMATIC_ANNOTATIONS['eye_id'],
            bbox=dict(facecolor='white',edgecolor='none',pad=.7))
        if schematic:
            for sign,point,kind in [('-',points[0],'lower'),('+',points[2],'upper')]:
                annotation=ax.annotate(rf'$a_{{{eye}}}^{{{sign}}}$',(point['display_time_ui'],point['amplitude']),
                    textcoords='offset points',fontsize=11,**SCHEMATIC_ANNOTATIONS[kind])
                annotation.set_path_effects([patheffects.Normal()])
    ax.set(xlim=(0,2),ylim=limits)
    ax.set_ylabel(f'Amplitude ({geometry["amplitude_unit"]})',labelpad=20)
    ax.set_xlabel('Phase (UI)',labelpad=16)
    ax.tick_params(labelsize=10.5)
    handles=[Line2D([],[],color='black',ls=':',lw=1.3,label='Shared phase'),Line2D([],[],color='black',lw=1.6,label='Diamond guides'),Line2D([],[],color='black',ls='none',marker='|',ms=10,label='Full timing boundaries')]
    figure.legend(handles=handles,loc='lower center',bbox_to_anchor=(.53,.045),ncol=3,frameon=False,fontsize=10,handlelength=2,columnspacing=1.2)
    figure._dual_tail_render_metadata=dict(mode='line schematic' if schematic else 'grayscale raw counts',normalization=settings.normalization,
        display_phase_ui=settings.display_phase,measurement_source=False,caption=CAPTION)
    return arrays


def export_drawings(record,output,settings=None,*,figure_number=None,schematic_only=False):
    """Same cached renderer for GUI and separate vector/raster drawing exports."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib import rc_context
    from .experiment_plotting import PLOT_LOCK
    settings=settings or record.plot_settings;output=Path(output);output.mkdir(parents=True,exist_ok=True)
    geometry=overlay_geometry(record)
    with PLOT_LOCK,rc_context({'svg.fonttype':'none','pdf.fonttype':42,'font.family':'DejaVu Sans'}):
        variants=[(True,'dual_tail_schematic')] if schematic_only else [(False,'dual_tail_grayscale'),(True,'dual_tail_schematic')]
        for schematic,name in variants:
            size=SCHEMATIC_SIZE_INCHES if schematic else (7.5,10.5)
            figure=Figure(figsize=size,dpi=150);FigureCanvasAgg(figure)
            arrays=render_overlay(figure,record,settings,schematic=schematic,figure_number=figure_number)
            for fmt in ('pdf','svg','png'):figure.savefig(output/f'{name}.{fmt}',dpi=600,facecolor='white')
            if arrays:np.savez_compressed(output/'dual_tail_raw_counts.npz',**arrays)
            figure.clear()
    (output/'dual_tail_vertices.json').write_text(json.dumps(geometry,indent=2,allow_nan=False),encoding='utf-8')
    (output/'dual_tail_display_projection.json').write_text(json.dumps(project_geometry(geometry,settings.display_phase),indent=2,allow_nan=False),encoding='utf-8')
    (output/'dual_tail_drawing_settings.json').write_text(json.dumps(dict(plot_settings=asdict(settings),figure_number=figure_number,size_inches=SCHEMATIC_SIZE_INCHES if schematic_only else [7.5,10.5],PNG_dpi=600,vector_lines_and_text=True,schematic_size_inches=SCHEMATIC_SIZE_INCHES,schematic_annotations=SCHEMATIC_ANNOTATIONS,schematic_only=schematic_only),indent=2),encoding='utf-8')
    (output/'captions.txt').write_text(CAPTION+'\n\nEstimator: empirical linear quantiles. Selected tails: '+json.dumps(geometry.get('tails',{}))+'.\nGrayscale: all eligible raw count samples; nearest display, white zero-count background. Black vector guides have white halos for legibility. Schematic: no raster density background.\n\n'+MIXTURE_NOTE+'\n',encoding='utf-8')
    return geometry
