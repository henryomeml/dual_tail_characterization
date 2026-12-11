"""Display-only trace reconstruction and supersampled linear coverage.

Nothing in this module is a measurement source. Raw samples/counts stay upstream.
"""
import time
import numpy as np
from matplotlib.backends.backend_agg import RendererAgg
from matplotlib.path import Path
from matplotlib.transforms import Affine2D
from .lane_connector import connector
from .lane_parameters import effective_parameters
from .eyes import extract_eye

MAX_WIDTH=960
MAX_HEIGHT=600
LINE_WIDTH_PIXELS=1.0


def evaluate_shared(w,positions,lookup):
    """Evaluate at source-sample coordinates, retaining actual consecutive lanes."""
    positions=np.asarray(positions,dtype=float)
    phase=positions/w.config.samples_per_ui
    segment=np.minimum(np.floor(phase).astype(int),len(w.symbol_endpoint_values)-2)
    segment=np.maximum(segment,0)
    u=np.clip(phase-segment,0,1)
    values=np.empty_like(phase)
    # A window spans only a few consecutive segments. Group by integer segment
    # directly rather than sorting thousands of duplicate two-column lane IDs.
    for index in np.unique(segment):
        mask=segment==index
        row=lookup[int(w.symbol_indices[index]),int(w.symbol_indices[index+1])]
        weight=connector(u[mask],row['kappa'],row['center'])
        left=w.symbol_endpoint_values[index];right=w.symbol_endpoint_values[index+1]
        values[mask]=left+weight*(right-left)
    return values


def sample_window(w,start,length):
    """Clip a saved polyline at the window edges; retain every interior vertex."""
    stop=start+length*w.config.samples_per_ui
    positions=np.unique(np.r_[start,np.arange(int(np.ceil(start)),int(np.floor(stop))+1),stop])
    values=np.interp(positions,np.arange(len(w.final)),w.final)
    return (positions-start)/w.config.samples_per_ui,values


def display_paths(record,length,settings,rows,width,supersampling,metadata):
    """Yield one independent display path at a time; no trace-to-trace joins."""
    data=record.data;w=data.waveform
    lookup={(r['start'],r['end']):r for r in effective_parameters(record.snapshot)}
    if w is not None:
        eye=extract_eye(w,length,phase_ui=settings.display_phase)
        possible=(data.mode in ('shared_endpoints','history_endpoints') and
                  w.config.waveform_mode=='shared_endpoints' and w.symbol_endpoint_values is not None and
                  w.symbol_endpoint_values.shape==(w.config.n_symbols,) and
                  w.config.noise_std==0 and w.config.channel_bandwidth_hz is None and
                  np.array_equal(w.final,w.noiseless))
        saved_scale=max(1.,float(np.max(np.abs(w.final))))
        for row_id in rows:
            start=float(eye.source_start_indices[row_id]);stop=start+length*w.config.samples_per_ui
            # Verify against saved sample vertices, not interpolated eye samples.
            # This prevents replacing a modified curve with a clean connector.
            check=np.arange(max(0,int(np.floor(start))),min(len(w.final)-1,int(np.ceil(stop)))+1)
            exact=possible and np.allclose(evaluate_shared(w,check,lookup),w.final[check],rtol=0,atol=5e-13*saved_scale)
            if exact:
                points=np.linspace(start,stop,width*supersampling+1)
                joins=np.arange(int(np.ceil(start/w.config.samples_per_ui)),int(np.floor(stop/w.config.samples_per_ui))+1)*w.config.samples_per_ui
                # Include each actual segment midpoint as a display vertex.
                mids=[]
                for segment in range(max(0,int(start//w.config.samples_per_ui)),min(len(w.symbol_indices)-1,int(stop//w.config.samples_per_ui)+1)):
                    lane=lookup[int(w.symbol_indices[segment]),int(w.symbol_indices[segment+1])]
                    midpoint=(segment+lane['center'])*w.config.samples_per_ui
                    if start<=midpoint<=stop:mids.append(midpoint)
                points=np.unique(np.r_[points,joins,mids])
                points=points[(points>=start)&(points<=stop)]
                x=(points-start)/w.config.samples_per_ui;y=evaluate_shared(w,points,lookup)
                metadata['exact_connector_traces']+=1
            else:
                x,y=sample_window(w,start,length);metadata['saved_sample_traces']+=1
            yield x,y
    else:
        raw=record.snapshot.to_dict();segments=data.arrays['segments'];labels=data.arrays['segment_labels']
        original=np.linspace(0,1,segments.shape[1])
        for row_id in rows:
            row=lookup[tuple(map(int,labels[row_id]))];saved=segments[row_id]
            expected=saved[0]+connector(original,row['kappa'],row['center'])*(saved[-1]-saved[0])
            exact=(raw['noise_model']=='trace_offset' and record.snapshot.config.noise_std==0 and np.allclose(expected,saved,rtol=0,atol=5e-13*max(1.,float(np.abs(saved).max()))))
            if exact:
                x=np.unique(np.r_[np.linspace(0,1,width*supersampling+1),row['center']])
                y=saved[0]+connector(x,row['kappa'],row['center'])*(saved[-1]-saved[0])
                metadata['exact_connector_traces']+=1
            else:
                x,y=original,saved;metadata['saved_sample_traces']+=1
            yield x,y


def accumulate_coverage(paths,length,limits,width,height,supersampling,line_width=LINE_WIDTH_PIXELS):
    """Reusable Agg canvas + one float accumulator; linear add, then area mean."""
    width=int(width);height=int(height);s=int(supersampling)
    if s not in (1,2,4):raise ValueError('Raster factor must be 1 (native comparison), 2 or 4')
    if not 1<=width<=MAX_WIDTH or not 1<=height<=MAX_HEIGHT:raise ValueError('Display grid exceeds bounded raster dimensions')
    renderer=RendererAgg(width*s,height*s,72)
    accumulator=np.zeros((height*s,width*s),dtype=np.float32)
    transform=Affine2D().translate(0,-limits[0]).scale(width*s/length,height*s/(limits[1]-limits[0]))
    gc=renderer.new_gc();gc.set_foreground((1.,1.,1.,1.));gc.set_antialiased(True)
    gc.set_linewidth(line_width*s);gc.set_capstyle('round');gc.set_joinstyle('round')
    rgba=np.asarray(renderer.buffer_rgba())
    margin=int(np.ceil(line_width*s))+3
    for x,y in paths:
        if not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
            raise ValueError('Display path contains non-finite saved values')
        low=max(0,int(np.floor((float(np.min(y))-limits[0])*height*s/(limits[1]-limits[0])))-margin)
        high=min(height*s,int(np.ceil((float(np.max(y))-limits[0])*height*s/(limits[1]-limits[0])))+margin+1)
        if high<=low:continue
        renderer.clear()
        path=Path(np.column_stack((x,y)));path.should_simplify=False
        renderer.draw_path(gc,path,transform)
        # Vectorized linear add over the path's bounded vertical region. Alpha
        # outside it is zero, so this equals a full image sum without sparse
        # index allocation or retaining a separate image for each trace.
        first,last=height*s-high,height*s-low
        np.add(accumulator[first:last],rgba[first:last,:,3],out=accumulator[first:last])
    gc.restore()
    image=accumulator.reshape(height,s,width,s).mean(axis=(1,3))/255.
    return image[::-1].copy()


def smooth_coverage(record,length,settings,rows,limits,width,height,*,pixel_scale=1.):
    started=time.perf_counter()
    width=max(1,min(MAX_WIDTH,int(width)));height=max(1,min(MAX_HEIGHT,int(height)))
    metadata=dict(eye_rendering='Smooth Eye',supersampling=settings.supersampling,
        displayed_traces=len(rows),subset_policy='first eligible traces in source order',display_row_ids=list(map(int,rows)),
        exact_connector_traces=0,saved_sample_traces=0,display_phase_ui=settings.display_phase,window_ui=length,
        line_width_final_pixels=LINE_WIDTH_PIXELS,line_width_grid_pixels=LINE_WIDTH_PIXELS*pixel_scale,display_grid=[width,height],amplitude_limits=list(map(float,limits)),
        accumulation='linear antialiased trace coverage; area downsample before intensity mapping',path_simplification=False,measurement_source=False)
    paths=display_paths(record,length,settings,rows,width,settings.supersampling,metadata)
    coverage=accumulate_coverage(paths,length,limits,width,height,settings.supersampling,line_width=LINE_WIDTH_PIXELS*pixel_scale)
    metadata['coverage_seconds']=time.perf_counter()-started
    metadata['peak_coverage']=float(coverage.max())
    # Relative to the displayed population, so the scale does not depend on SS.
    intensity=coverage/max(1,len(rows))
    return intensity,metadata
