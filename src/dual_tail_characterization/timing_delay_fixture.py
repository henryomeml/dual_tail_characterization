"""Controlled common-clock translation fixture, not a general delay estimator."""
from dataclasses import replace
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from matplotlib.figure import Figure
from .shared_endpoints import logistic_weight
from .numerical_channels import read_table, build_capture, ChannelStore
from .channel_analysis import ImportedAdapter, ChannelSettings, AnalysisSession
from .channel_comparison import export_comparison
from .eye_height import analyze_run


def wrap_difference(b, a, period=1.):
    """Principal signed difference; used only for this explicitly common-clock fixture."""
    return float((b-a+period/2)%period-period/2)


def evaluate_realization(waveform, time_ui):
    """Evaluate one unfiltered common-logistic realization, without drawing anything."""
    time_ui=np.asarray(time_ui,dtype=float)
    endpoints=waveform.symbol_endpoint_values
    if endpoints is None or waveform.config.channel_bandwidth_hz is not None or waveform.config.noise_std!=0:
        raise ValueError('Fixture evaluation requires saved unfiltered shared endpoints without sample-wise noise.')
    x=time_ui-.5
    epsilon=16*np.finfo(float).eps*len(endpoints)
    if not np.all(np.isfinite(x)) or np.any(x < -epsilon) or np.any(x > len(endpoints)-1+epsilon):
        raise ValueError('Shifted evaluation is outside the realized connector support; add margins.')
    x=np.clip(x,0,len(endpoints)-1)
    index=np.minimum(np.floor(x).astype(int),len(endpoints)-2)
    phase=x-index
    return endpoints[index]+(endpoints[index+1]-endpoints[index])*logistic_weight(
        np.clip(phase,0.,1.),waveform.metadata['effective_kappa'])


def make_pair(waveform, *, core_symbols=6144, margin_symbols=32, delay_ui=.01, samples_per_ui=128):
    if core_symbols<4 or margin_symbols<2 or samples_per_ui<4 or not 0<delay_ui<.5:
        raise ValueError('Positive interior delay, >=4 core UIs/samples per UI, and >=2 margin symbols required.')
    if margin_symbols+core_symbols >= len(waveform.symbol_endpoint_values)-1:
        raise ValueError('Insufficient common interior support.')
    # Verify the restricted fixture evaluator against the actual accepted generator.
    reconstructed=evaluate_realization(waveform,waveform.time/waveform.config.symbol_period)
    if not np.allclose(reconstructed,waveform.final,rtol=0,atol=1e-10):
        raise ValueError('Configured waveform is not represented by common normalized logistic connectors.')
    grid=margin_symbols+np.arange(core_symbols*samples_per_ui+1)/samples_per_ui
    a=evaluate_realization(waveform,grid)
    b=evaluate_realization(waveform,grid-delay_ui)
    return grid,a,b


def interpolation_bounds(waveform, samples_per_ui):
    """A-priori bounds for this bounded common-logistic fixture, not regression tolerances."""
    k=waveform.metadata['effective_kappa'];dt=1/samples_per_ui
    scale=float(np.max(np.abs(np.diff(waveform.symbol_endpoint_values))))
    normalization=np.tanh(k/4)
    # On a monotone logistic crossing bracket, |V''| / min V' <= k exp(k dt).
    root=k*np.exp(k*dt)*dt*dt/8
    curvature=scale*k*k/(6*np.sqrt(3)*normalization)
    endpoint_slope=scale*k/(4*normalization)/np.cosh(k/4)**2
    # Include an endpoint derivative jump if a shifted sampling cell spans a join.
    amplitude=curvature*dt*dt/8+2*endpoint_slope*dt/4
    return dict(sample_interval_ui=dt,per_crossing_ui=root,
                boundary_shift_ui=2*root+1e-10,EW_invariance_ui=4*root+1e-10,
                corresponding_phase_EH_V=4*amplitude+1e-10,
                amplitude_interpolation_V=amplitude,
                maximum_slope_V_per_UI=scale*k/(4*normalization),
                derivation='Linear interpolation error <= max|V second derivative| h^2/8; '
                'logistic slope ratios bounded by exp(k h); quantiles are 1-Lipschitz in matched samples. '
                'Amplitude bound includes the derivative jump at shared endpoints.')


def diagnostic_plot(waveform, grid, a, b, output, delay_ui):
    symbols=waveform.symbol_indices
    candidates=np.flatnonzero((symbols[:-1]==0)&(symbols[1:]==3))
    j=next(int(i) for i in candidates if grid[0]+2<i+.5<grid[-1]-2)
    low,high=waveform.symbol_endpoint_values[j:j+2]
    amplitude=1.5
    k=waveform.metadata['effective_kappa']
    fraction=(amplitude-low)/(high-low)
    u=.5+2/k*np.arctanh((2*fraction-1)*np.tanh(k/4))
    center=j+.5+u
    fine=np.linspace(center-.065,center+.075,3001)
    fig=Figure(figsize=(8,4.8),dpi=120);ax=fig.add_subplot()
    ax.plot(fine-center,evaluate_realization(waveform,fine),'k-',label='A: same realized connector')
    ax.plot(fine-center,evaluate_realization(waveform,fine-delay_ui),'k--',label='B: delayed +0.01 UI')
    mask=(grid>=fine[0])&(grid<=fine[-1])
    ax.plot(grid[mask]-center,a[mask],'ko',ms=3,label='Saved A samples')
    ax.plot(grid[mask]-center,b[mask],'ks',ms=3,mfc='white',label='Saved B samples')
    ax.axhline(amplitude,color='.5',lw=.7)
    for x in (0,delay_ui):ax.axvline(x,color='black',ls=':',lw=1)
    y=float(evaluate_realization(waveform,np.array([center-.055]))[0])
    ax.annotate('',xy=(delay_ui,y),xytext=(0,y),arrowprops=dict(arrowstyle='<->',color='black'))
    ax.annotate(f'Known separation +{delay_ui:g} UI = {delay_ui*waveform.config.symbol_period*1e12:g} ps',xy=(delay_ui/2,y),xytext=(25,-28),
                textcoords='offset points',ha='left',arrowprops=dict(arrowstyle='-',lw=.6))
    ax.set(xlabel='Time relative to one common A crossing reference (UI)',ylabel='Amplitude (V)',
           title='Controlled pure delay on a common acquisition grid')
    ax.set_xticks(np.arange(-.06,.071,.01));ax.legend(fontsize=8,loc='upper left')
    ax.grid(alpha=.15);fig.tight_layout()
    for extension in ('png','pdf','svg'):fig.savefig(output/f'delay_transition.{extension}',dpi=200)
    return dict(source_connector_index=j,decision_amplitude_V=amplitude,
                analytical_A_crossing_ui=float(center),analytical_B_crossing_ui=float(center+delay_ui),
                note='One common x-origin for both traces; no independent centering.')


def render_pair_views(session, output):
    import tkinter as tk
    from .gui import PamApplication
    root=tk.Tk();app=PamApplication(root);errors=[]
    root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
    try:
        app.open_two_channel();window=app.two_channel_window
        for key in ('A','B'):window.set_capture(key,session.store.channels[key])
        window.store=session.store;window.analysis.session=session
        window.relationship.set(session.store.relationship);window.analysis.refresh()
        for key in ('A','B'):
            window.views[key]['width'].set('2');window.redraw(key)
            window.views[key]['fig'].savefig(output/f'eye_{key}_common_folding.png',dpi=160)
        root.update()
        assert window.store.channels['A'].reference_ui==window.store.channels['B'].reference_ui==0.
        assert not errors,errors
        return dict(status='passed',both_reference_offsets_UI=0.,independent_alignment_applied=False,
                    callback_errors=errors)
    finally:app.close()


def run_delay_example(output, *, core_symbols=6144, samples_per_ui=128, gui_views=False):
    from .experiment_config import preset, ExperimentConfig
    from .experiment_backend import generate_experiment
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    delay=.01;margin=32
    raw=preset().to_dict()
    raw['base'].update(n_symbols=core_symbols+2*margin,samples_per_ui=samples_per_ui)
    for level in raw['levels']:level['sigma']=.02
    snapshot=ExperimentConfig.parse(raw);w=generate_experiment(snapshot).waveform
    grid,a,b=make_pair(w,core_symbols=core_symbols,margin_symbols=margin,delay_ui=delay,samples_per_ui=samples_per_ui)
    paths=[output/'known_pam4_A.csv',output/'known_pam4_B_delay_0p01UI.csv']
    for path,values in zip(paths,(a,b)):
        np.savetxt(path,np.c_[grid*w.config.symbol_period*1e9,values],delimiter=',',
                   header='time_ns,amplitude_V',comments='')
    np.savez_compressed(output/'source_realization.npz',symbol_indices=w.symbol_indices,
                        endpoints=w.symbol_endpoint_values,endpoint_standard_normals=w.endpoint_standard_normals)
    settings=ChannelSettings();store=ChannelStore();session=AnalysisSession(store)
    store.relationship='Simultaneous capture with a shared time reference'
    for key,path in zip(('A','B'),paths):
        capture=build_capture(read_table(path),amplitude_column='amplitude_V',time_column='time_ns',name=f'Fixture Channel {key}',
                              time_unit='ns',symbol_period_s=w.config.symbol_period)
        store.replace(key,capture)
    assert np.array_equal(store.channels['A'].time,store.channels['B'].time)
    for key in ('A','B'):session.analyze(key)
    results={k:session.current(k) for k in ('A','B')}
    assert all(r and r['status']=='complete' and r['shared_phase']['status']=='converged' for r in results.values())
    adapters={k:ImportedAdapter(store.channels[k],settings) for k in ('A','B')}
    assert [r['label'] for r in adapters['A'].records]==[r['label'] for r in adapters['B'].records]
    bounds=interpolation_bounds(w,samples_per_ui)
    positions=[];checks=[]
    for eye in range(3):
        widths={k:adapters[k].width(adapters[k].record,settings.ew(eye,eye+.5)) for k in ('A','B')}
        empirical={k:next(r for r in widths[k].rows if r['estimate_type']=='empirical') for k in widths}
        for metric in ('ell_ui','r_ui','timing_center_ui','EW_full_ui'):
            av,bv=(empirical[k][metric] for k in ('A','B'))
            difference=wrap_difference(bv,av) if metric!='EW_full_ui' else bv-av
            expected=0. if metric=='EW_full_ui' else delay
            tolerance=bounds['EW_invariance_ui'] if metric=='EW_full_ui' else bounds['boundary_shift_ui']
            positions.append(dict(eye_id=eye,definition='Fixed common amplitude; nominal clock reference',
                amplitude_V=eye+.5,metric=metric,A=av,B=bv,B_minus_A_UI=difference,
                expected_UI=expected,residual_UI=difference-expected,tolerance_UI=tolerance))
            checks.append(abs(difference-expected)<=tolerance)
        events_a={(e['side'],e['source_record_id']):e for e in widths['A'].crossings if e['acceptance_status']=='accepted'}
        events_b={(e['side'],e['source_record_id']):e for e in widths['B'].crossings if e['acceptance_status']=='accepted'}
        assert events_a.keys()==events_b.keys(),'Receiver decisions/capture support changed; matched reference not valid'
        event_errors=[]
        for key,event in events_a.items():
            j=margin+event['source_record_id']
            low,high=w.symbol_endpoint_values[j:j+2]
            p=(eye+.5-low)/(high-low)
            u=.5+2/w.metadata['effective_kappa']*np.arctanh((2*p-1)*np.tanh(w.metadata['effective_kappa']/4))
            exact=u+(1 if event['side']=='right' else 0)
            event_errors.extend((abs(event['crossing_time_ui']-exact),abs(events_b[key]['crossing_time_ui']-exact-delay)))
        checks.append(max(event_errors)<=bounds['per_crossing_ui']+1e-10)
        positions.append(dict(eye_id=eye,definition='Matched physical-event diagnostic',metric='max crossing interpolation error',
                              left_accepted=empirical['A']['left_accepted'],right_accepted=empirical['A']['right_accepted'],maximum_error_UI=max(event_errors),
                              tolerance_UI=bounds['per_crossing_ui']))
    phases={k:results[k]['shared_phase']['final_phase_ui'] for k in results}
    phase_difference=wrap_difference(phases['B'],phases['A'])
    checks.append(abs(phase_difference-delay)<=bounds['boundary_shift_ui']+2*settings.phase_tolerance_ui)
    corresponding={k:analyze_run(adapters[k].record,settings.eh(phases['A']-.5+(delay if k=='B' else 0))) for k in adapters}
    assert ([p['source_observation_ids'] for p in corresponding['A'].populations] ==
            [p['source_observation_ids'] for p in corresponding['B'].populations]), 'EH observation populations differ'
    for eye in range(3):
        values={k:next(r for r in corresponding[k].rows if r['eye_id']==eye and r['estimate_type']=='empirical')['EH'] for k in corresponding}
        checks.append(abs(values['B']-values['A'])<=bounds['corresponding_phase_EH_V'])
        own={k:next(r for r in results[k]['metrics'] if r['eye_id']==eye and r['metric']=='EH_shared')['value'] for k in results}
        own_width={k:next(r for r in results[k]['metrics'] if r['eye_id']==eye and r['metric']=='EW' and r['unit']=='UI')['value'] for k in results}
        own_tolerance=bounds['corresponding_phase_EH_V']+2*bounds['maximum_slope_V_per_UI']*abs(phase_difference-delay)
        checks.extend((abs(own['B']-own['A'])<=own_tolerance,
                       abs(own_width['B']-own_width['A'])<=bounds['EW_invariance_ui']))
        positions.append(dict(eye_id=eye,definition='Corresponding refined phases t_B = t_A + imposed delay',metric='EH',
                              unit='V',A=values['A'],B=values['B'],difference=values['B']-values['A'],tolerance=bounds['corresponding_phase_EH_V']))
        positions.append(dict(eye_id=eye,definition='After independent shared-phase refinement',metric='EH',unit='V',
                              A=own['A'],B=own['B'],difference=own['B']-own['A'],tolerance=own_tolerance))
        positions.append(dict(eye_id=eye,definition='After independent shared-phase refinement',metric='EW',unit='UI',
                              A=own_width['A'],B=own_width['B'],difference=own_width['B']-own_width['A'],tolerance=bounds['EW_invariance_ui']))
    plot=diagnostic_plot(w,grid,a,b,output,delay)
    exported=export_comparison(session,output/'comparison_exports')
    gui_check=render_pair_views(session,output) if gui_views else None
    details=dict(status='passed' if all(checks) else 'failed',seed=w.config.seed,known_imposed_B_delay_UI=delay,
        known_imposed_B_delay_seconds=delay*w.config.symbol_period,UI_seconds=w.config.symbol_period,
        sampling_interval_seconds=w.config.symbol_period/samples_per_ui,samples_per_UI=samples_per_ui,
        common_acquisition_origin_seconds=0.,common_capture_start_seconds=float(grid[0]*w.config.symbol_period),
        common_capture_end_seconds=float(grid[-1]*w.config.symbol_period),retained_UI_count=core_symbols,
        margin_symbols_per_side=margin,source_configuration=raw,
        construction='One accepted generator realization; common normalized logistic connectors evaluated at t and t - 0.01 UI. '
        'One common interior timestamp grid. No second RNG draw, interpolation of sampled source, timestamp-only shift, roll, alignment or endpoint extension.',
        common_folding_reference_UI=0.,common_time_reference=True,
        independent_refined_phases_UI=phases,wrapped_refined_phase_B_minus_A_UI=phase_difference,
        center_eye_ids={k:results[k]['center_eye_id'] for k in results},
        receiver_decisions_changed=0,bounds=bounds,positions=positions,plot=plot,comparison_export=str(exported),gui_check=gui_check,
        reference_scope='Controlled fixture with known common clock and imposed delay. Not a general-purpose delay estimator. '
                        'General comparison still suppresses cross-channel position differences.')
    details['source_file_sha256']={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    (output/'fixture_validation.json').write_text(json.dumps(details,indent=2,allow_nan=False))
    with (output/'fixture_reference_positions.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        fields=list(dict.fromkeys(k for r in positions for k in r));writer=csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader();writer.writerows(positions)
    write_delay_report(details,output)
    assert all(checks),'Fixture checks failed; inspect fixture_validation.json (accepted tolerances unchanged)'
    return dict(directory=str(output.resolve()),validation=str((output/'fixture_validation.json').resolve()),
                comparison_export=str(exported),status=details['status'])


def write_delay_report(details, output):
    """Human-readable summary; numerical results remain in JSON and CSV."""
    output=Path(output)
    d=details;phase=d['independent_refined_phases_UI'];bounds=d['bounds']
    fixed=[r for r in d['positions'] if r['definition'].startswith('Fixed common')]
    eh=[r for r in d['positions'] if r['definition'].startswith('Corresponding refined')]
    own=[r for r in d['positions'] if r['definition'].startswith('After independent')]
    rows=['# Controlled +0.01 UI paired fixture — validation report','',f'Status: **{d["status"]}**.',
          '', '## Known imposed delay','',
          f'B is the same realized continuous waveform evaluated at t - 0.01 UI, on A’s unchanged timestamp grid. '
          f'The imposed delay is +0.01 UI = {d["known_imposed_B_delay_seconds"]*1e12:g} ps. '
          f'Seed {d["seed"]}; {d["retained_UI_count"]} retained UIs; {d["samples_per_UI"]} samples/UI; '
          f'UI {d["UI_seconds"]*1e12:g} ps; sample interval {d["sampling_interval_seconds"]*1e12:g} ps.',
          'One accepted generator realization supplies both files. Exact endpoint-normalized logistic evaluation, '
          '32-symbol margins, and one common interior interval avoid resampling the saved source, timestamp-only '
          'offsets, random redraws, circular rolls, wraparound or fabricated endpoint crossings.',
          '', '## Measurements against the common fixture reference','',
          'All rows below use identical fixed decision amplitudes and the same nominal clock coordinates. '
          'Principal signed phase differences are unwrapped before reporting B minus A.',
          '', '| Eye | Left shift (UI) | Right shift (UI) | Center shift (UI) | Full EW change (UI) |',
          '|---|---|---|---|---|']
    for eye in range(3):
        by={r['metric']:r for r in fixed if r['eye_id']==eye}
        rows.append('| '+str(eye)+' | '+' | '.join(f'{by[k]["B_minus_A_UI"]:+.9f}' for k in
                    ('ell_ui','r_ui','timing_center_ui','EW_full_ui'))+' |')
    rows += ['', f'Maximum boundary-shift error relative to +0.01 UI: '
             f'{max(abs(r["residual_UI"]) for r in fixed if r["metric"] in ("ell_ui","r_ui")):.9g} UI.',
             '', '## After independent phase refinement','',
             f'A shared phase = {phase["A"]:.12f} UI; B = {phase["B"]:.12f} UI; '
             f'wrapped B minus A = {d["wrapped_refined_phase_B_minus_A_UI"]:+.12f} UI.',
             f'Selected center eyes: {d["center_eye_ids"]}. Both display folding offsets stay at 0 UI; '
             'no independently measured center is subtracted from either waveform. '
             'Independent refinement follows the delay rather than demonstrating its absence.',
             f'Maximum |EH B minus A| at explicitly corresponding phases: '
             f'{max(abs(r["difference"]) for r in eh):.9g} V. '
             f'After independent refinement: {max(abs(r["difference"]) for r in own if r["metric"]=="EH"):.9g} V. '
             f'Maximum independently refined full EW change: '
             f'{max(abs(r["difference"]) for r in own if r["metric"]=="EW"):.9g} UI.',
             '', '## Tolerances and residuals','',
             f'This new fixture uses derived bounds: per-crossing interpolation {bounds["per_crossing_ui"]:.9g} UI; '
             f'boundary translation {bounds["boundary_shift_ui"]:.9g} UI; full EW invariance '
             f'{bounds["EW_invariance_ui"]:.9g} UI; corresponding-phase EH '
             f'{bounds["corresponding_phase_EH_V"]:.9g} V. These are conservative new-fixture bounds; '
             'no accepted regression tolerance was changed.',
             bounds['derivation'],
             'Quantile perturbations are bounded using identical source observation/event populations. '
             'The independent-phase EH bound additionally includes maximum connector slope times the observed '
             'phase residual. Population IDs match; receiver decisions changed: 0. Capture boundaries are common '
             'and nominal centers have interior support, so they do not explain an A/B population difference. '
             'Residuals arise from sampling/interpolation and the resulting refinement/section changes. '
             'EH and EW are expected to remain approximately unchanged; differences are not forced nonzero.',
             '', '## Outputs and use','',
             '`known_pam4_A.csv`, `known_pam4_B_delay_0p01UI.csv`, `source_realization.npz`, '
             '`fixture_validation.json`, `fixture_reference_positions.csv`, '
             '`delay_transition.png/.pdf/.svg`, and optional `eye_A/B_common_folding.png`.',
             f'General comparison export: `{d["comparison_export"]}`.',
             'The general comparison deliberately leaves cross-channel phase/center differences unavailable. '
             'Known-reference timing checks live separately in fixture_reference_positions.csv; '
             'this is not a newly validated general-purpose delay estimator.',
             '', '## Reproduce','',
             '```powershell','Set-Location C:\\dev\\codex\\dual_tail_characterization',
             '.\\.venv\\Scripts\\python.exe scripts/two_channel_analysis_demo.py --delay-pair-only --delay-pair-gui --output-dir runs/two_channel_delay',
             '.\\run_gui.bat','```','',
             'Load A/B CSVs in Two-Channel Import. Both: continuous waveform, time_ns/ns, amplitude_V/V, '
             'no segment column, symbol period 100 ps (10 GBaud), PAM4, folding offset 0 UI. '
             'Declare simultaneous capture with a shared time reference. Both analysis settings: '
             'levels [0,1,2,3], empirical, initial common phase 1 UI, all four tails 0.01, other defaults. '
             'Analyze both; use the 2UI selector for the separate eye views; export comparison into a fresh '
             'timestamped directory. Do not put 0.01 in B’s folding offset, shift timestamps, align traces, '
             'or subtract independently refined centers. Keep fixture_validation.json with exported results.',
             '', 'Source realization/configuration, hashes and precise numeric positions are retained in the JSON/NPZ/CSV. '
             'Sampling and these fixture checks do not establish a general delay estimator, BER claim or compliance criterion.']
    (output/'VALIDATION_REPORT.md').write_text('\n'.join(rows)+'\n',encoding='utf-8')
