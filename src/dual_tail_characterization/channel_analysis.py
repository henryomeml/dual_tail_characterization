"""Imported population adapter; accepted EH/EW/Task 1/2 equations are reused."""
from dataclasses import dataclass, asdict, replace
from types import SimpleNamespace
import hashlib
import json
import numpy as np
from .numerical_channels import TIME_UNITS
from .eye_height import EHSettings, analyze_populations, analyze_run
from .eye_width import EWSettings, EWResult, analyze_crossing_populations, crossing_in_segment
from .shared_phase import SharedPhaseSettings, refine_shared_phase
from .eye_timing import compute_eye_timing, geometry
from .amplitude_metrics import summarize_levels, moment_metrics


@dataclass(frozen=True)
class ChannelSettings:
    levels: tuple = (0., 1., 2., 3.)
    method: str = 'empirical'
    initial_phase_ui: float = 1.
    alpha_lower: float = .01
    alpha_upper: float = .01
    alpha_left: float = .01
    alpha_right: float = .01
    amplitude_components: int = 1
    left_components: int = 1
    right_components: int = 1
    amplitude_variance_floor: float = 1e-8
    timing_variance_floor_ui2: float = 1e-10
    fit_seed: int = 123
    fit_iterations: int = 500
    fit_tolerance: float = 1e-7
    min_tail_observations: float = 10.
    min_accepted: int = 20
    max_exclusion_rate: float = .01
    phase_tolerance_ui: float = 1e-4
    midpoint_tolerance: float = 1e-4
    refinement_iterations: int = 20
    max_interpolation_gap_ui: float = .25
    nominal_level_tolerance_fraction: float = .35

    def __post_init__(self):
        levels = tuple(float(v) for v in self.levels)
        if len(levels) < 2 or not np.all(np.isfinite(levels)) or np.any(np.diff(levels) <= 0):
            raise ValueError('Declare finite, strictly increasing nominal level centers in amplitude units.')
        object.__setattr__(self, 'levels', levels)
        if self.method not in ('empirical', 'fitted', 'both'):
            raise ValueError('Method must be empirical, fitted, or both.')
        self.eh(.5)
        self.ew(0, 0.)
        self.shared()
        if not np.isfinite(self.max_interpolation_gap_ui) or not 0 < self.max_interpolation_gap_ui <= 1:
            raise ValueError('Maximum interpolation gap must lie in (0,1] UI.')
        if not np.isfinite(self.nominal_level_tolerance_fraction) or not 0 < self.nominal_level_tolerance_fraction < .5:
            raise ValueError('Nominal-level tolerance must lie in (0,0.5) of adjacent spacing.')
        if not .5 <= self.initial_phase_ui < 1.5:
            raise ValueError('Initial common phase must lie in [0.5,1.5) UI.')

    def eh(self, phase):
        return EHSettings(phase_ui=phase, alpha_lower=self.alpha_lower, alpha_upper=self.alpha_upper,
                          component_counts=(self.amplitude_components,), variance_floor=self.amplitude_variance_floor,
                          fit_seed=self.fit_seed, max_iterations=self.fit_iterations, fit_tolerance=self.fit_tolerance,
                          min_tail_observations=self.min_tail_observations)

    def ew(self, eye, amplitude):
        return EWSettings(eye_id=eye, amplitude_source='manual', manual_amplitude=amplitude,
                          alpha_left=self.alpha_left, alpha_right=self.alpha_right,
                          left_components=self.left_components, right_components=self.right_components,
                          variance_floor_ui2=self.timing_variance_floor_ui2, fit_seed=self.fit_seed,
                          max_iterations=self.fit_iterations, fit_tolerance=self.fit_tolerance,
                          min_tail_observations=self.min_tail_observations, min_accepted=self.min_accepted,
                          max_exclusion_rate=self.max_exclusion_rate)

    def shared(self):
        return SharedPhaseSettings(initial_phase_ui=self.initial_phase_ui,
            alpha_lower=self.alpha_lower, alpha_upper=self.alpha_upper, alpha_left=self.alpha_left,
            alpha_right=self.alpha_right, min_tail_observations=self.min_tail_observations,
            min_accepted=self.min_accepted, max_exclusion_rate=self.max_exclusion_rate,
            phase_tolerance_ui=self.phase_tolerance_ui, amplitude_midpoint_tolerance=self.midpoint_tolerance,
            max_iterations=self.refinement_iterations)


def signature(capture, settings):
    digest = hashlib.sha256(json.dumps(dict(metadata=metadata(capture), settings=asdict(settings)), sort_keys=True).encode())
    for array in (capture.time, capture.amplitude):
        digest.update(array.tobytes())
    return digest.hexdigest()


def metadata(c):
    return {key: getattr(c, key) for key in ('name', 'wavelength_label', 'wavelength_nm', 'source',
            'columns', 'amplitude_unit', 'time_unit', 'structure', 'time_basis', 'symbol_period_s',
            'pam_order', 'reference_ui', 'segments', 'segment_labels')} | dict(
            sample_count=len(c.time), symbol_rate_baud=1/c.symbol_period_s,
            timing_reference='User-declared nominal folding reference; no recovered clock',
            conditioning='Receiver decisions at fixed nominal centers using declared adjacent-level midpoints; not transmitted labels',
            slice='One linearly interpolated observation per supported nominal UI center; no averaging window')


class ImportedAdapter:
    def __init__(self, capture, settings):
        if len(settings.levels) != capture.pam_order:
            raise ValueError('Number of declared nominal centers must equal the imported PAM order.')
        self.capture, self.settings = capture, settings
        self.records = []
        self.transitions = []
        thresholds = (np.array(settings.levels[:-1])+settings.levels[1:])/2
        for segment_id, (start, stop) in enumerate(capture.segments):
            times = capture.time[start:stop]*TIME_UNITS[capture.time_unit]/capture.symbol_period_s-capture.reference_ui
            # NumPy interp copies a read-only fp on every call. Keep one private
            # writable interpolation buffer; the imported originals stay read-only.
            # NumPy interp copies a read-only fp on every call. Keep one private
            # writable interpolation buffer; the imported originals stay read-only.
            values = capture.amplitude[start:stop].copy().copy()
            # Each segment keeps its actual coordinate; never concatenate for interpolation.
            first = int(np.ceil(times[0]-.5-1e-10))
            last = int(np.floor(times[-1]-.5+1e-10))
            if last-first > 5_000_000:
                raise ValueError('More than 5 million declared UIs in one record; check time units and symbol rate.')
            centers = np.arange(first, last+1, dtype=float)+.5
            nominal_values=np.interp(centers,times,values)
            labels = np.searchsorted(thresholds,nominal_values)
            spacing=np.diff(settings.levels)
            local = []
            for center, label, nominal in zip(centers, labels, nominal_values):
                adjacent=min(spacing[max(0,label-1)],spacing[min(label,len(spacing)-1)])
                eligible_label=(supported(times,center,settings.max_interpolation_gap_ui) and
                    abs(nominal-settings.levels[label]) <= settings.nominal_level_tolerance_fraction*adjacent)
                entry = dict(id=len(self.records), segment_id=segment_id, center=float(center), label=int(label),
                             label_supported=eligible_label,times=times, values=values)
                self.records.append(entry)
                local.append(entry)
            for a, b in zip(local, local[1:]):
                self.transitions.append((a, b))
        # Adapter protocol travels through accepted Task 1/2 temporary records via snapshot.
        config = SimpleNamespace(levels=settings.levels, amplitude_unit=capture.amplitude_unit,
                                 symbol_period=capture.symbol_period_s)
        wave = SimpleNamespace(time=capture.time*TIME_UNITS[capture.time_unit], final=capture.amplitude,
                               symbol_indices=np.array([r['label'] for r in self.records]),
                               symbol_centers=np.array([r['center'] for r in self.records]),
                               valid_interval=None)
        self.record = SimpleNamespace(run_id=signature(capture, settings),
            snapshot=SimpleNamespace(config=config, mode='imported_numerical', import_adapter=self,
                                     snapshot_json=json.dumps(dict(metadata=metadata(capture), settings=asdict(settings)), sort_keys=True)),
            data=SimpleNamespace(waveform=wave), eh_result=None)

    def populations(self, phase):
        samples = [[] for _ in self.settings.levels]
        ids = [[] for _ in samples]
        for r in self.records:
            target = r['center']+phase-.5
            if r['label_supported'] and r['times'][0] <= target <= r['times'][-1] and supported(r['times'],target,self.settings.max_interpolation_gap_ui):
                samples[r['label']].append(float(np.interp(target, r['times'], r['values'])))
                ids[r['label']].append(r['id'])
        return list(map(np.asarray, samples)), ids

    def amplitude(self, record, settings):
        settings = replace(settings, component_counts=(self.settings.amplitude_components,),
                           variance_floor=self.settings.amplitude_variance_floor, fit_seed=self.settings.fit_seed,
                           max_iterations=self.settings.fit_iterations, fit_tolerance=self.settings.fit_tolerance)
        samples, ids = self.populations(settings.phase_ui)
        return analyze_populations(samples, [None]*len(samples), settings, run_id=record.run_id,
            unit=self.capture.amplitude_unit, source_ids=ids,
            reference_reason='No prescribed imported conditional distribution',
            population=metadata(self.capture)['conditioning'])

    def width(self, record, settings):
        settings = replace(settings, left_components=self.settings.left_components,
            right_components=self.settings.right_components, variance_floor_ui2=self.settings.timing_variance_floor_ui2,
            fit_seed=self.settings.fit_seed, max_iterations=self.settings.fit_iterations,
            fit_tolerance=self.settings.fit_tolerance)
        eye = settings.eye_id
        if eye < 0 or settings.manual_amplitude is None:
            raise ValueError('Imported EW requires one explicit eye and amplitude section.')
        populations = [[], []]
        counts = [dict(eligible=0, accepted=0, missing=0, ambiguous=0, invalid_support=0) for _ in range(2)]
        events = []
        for a, b in self.transitions:
            if not a['label_supported'] or not b['label_supported']:
                continue
            if not min(a['label'], b['label']) <= eye < max(a['label'], b['label']):
                continue
            times, values = a['times'], a['values']
            start, end = a['center'], b['center']
            # Include actual saved vertices and linearly clipped endpoints only inside this segment.
            first = np.searchsorted(times, start, side='right')
            last = np.searchsorted(times, end, side='left')
            t = np.r_[start, times[first:last], end]
            v = np.interp(t, times, values)
            if np.max(np.diff(t)) > self.settings.max_interpolation_gap_ui*(1+1e-9):
                status, reason, roots = 'invalid_support', 'sample gap exceeds configured interpolation support', ()
            else:
                status, reason, roots = crossing_in_segment(t, v, settings.manual_amplitude)
            for side, center in ((0, b['center']), (1, a['center'])):
                # Match the accepted continuous extractor's interior central-symbol rule.
                central = b if side == 0 else a
                if self.capture.structure == 'Continuous waveform' and not 1 <= central['id'] < len(self.records)-1:
                    continue
                counts[side]['eligible'] += 1
                counts[side][status] += 1
                coordinate = roots[0]-center+1 if status == 'accepted' else None
                if coordinate is not None:
                    populations[side].append(coordinate)
                events.append(dict(eye_id=eye, side=('left','right')[side],
                    segment_id=a['segment_id'], source_record_id=a['id'], start_level_id=a['label'],
                    end_level_id=b['label'], direction='rising' if b['label']>a['label'] else 'falling',
                    label_origin='nominal-center receiver decision',acceptance_status=status, reason=reason,
                    crossing_time_ui=coordinate, crossing_source_ui=roots[0] if roots else None))
        result = analyze_crossing_populations(*populations, settings, run_id=record.run_id, eye_id=eye,
            amplitude=settings.manual_amplitude, period=self.capture.symbol_period_s, counts=counts)
        for row in result.rows:
            row['population'] = metadata(self.capture)['conditioning']+'; unique crossings within original segment only'
            row['amplitude_unit'] = self.capture.amplitude_unit
        return replace(result, crossings=tuple(events), event_status=tuple(dict(side=side,**count)
            for side,count in zip(('left','right'),counts)),validation=result.validation+(
                dict(nominal_transition_count=len(self.transitions),
                     excluded_unknown_receiver_class=sum(not a['label_supported'] or not b['label_supported'] for a,b in self.transitions),
                     reason='Unknown receiver classes are not invented as eligible transmitted transitions'),))


def supported(times, target, limit):
    i=int(np.searchsorted(times,target))
    if i < len(times) and abs(times[i]-target)<1e-10:
        return True
    return 0 < i < len(times) and times[i]-times[i-1] <= limit*(1+1e-9)


def metric(eye, name, method, unit, value=None, status='unavailable', reason='', **extra):
    return dict(eye_id=eye, metric=name, method=method, unit=unit, value=value,
                status=status, reason=reason, **extra)


def analyze_capture(capture, settings):
    adapter = ImportedAdapter(capture, settings)
    record = adapter.record
    sp = refine_shared_phase(record, settings.shared())
    phase = sp.final_phase_ui if sp.status == 'converged' else settings.initial_phase_ui
    eh = analyze_run(record, settings.eh(phase-.5))
    methods = ('empirical','fitted') if settings.method == 'both' else (settings.method,)
    rows, widths = [], []
    def add(eye, name, kind, unit, value, valid, reason=''):
        closed = valid and value is not None and (name.startswith('EH') or name=='EW') and value<=0
        rows.append(metric(eye,name,kind,unit,value if valid else None,'valid' if valid else 'unavailable',
                           'Closed: nonpositive signed opening' if closed else '' if valid else reason))
    for eye in range(capture.pam_order-1):
        for kind in methods:
            # Task 1 is the accepted empirical center selector, even for fitted reporting.
            add(eye,'shared_phase','empirical','UI',sp.final_phase_ui,sp.status=='converged',sp.status+': '+sp.reason)
            add(eye,'shared_phase','empirical','s',None if sp.final_phase_ui is None else sp.final_phase_ui*capture.symbol_period_s,
                sp.status=='converged',sp.status+': '+sp.reason)
            height = next(r for r in eh.rows if r['eye_id']==eye and r['estimate_type']==kind)
            valid = height['EH'] is not None and height['tail_support_status']=='supported'
            add(eye,'EH_shared' if sp.status=='converged' else 'EH_initial_slice',kind,capture.amplitude_unit,
                height['EH'],valid,height['status']+'; '+height['tail_support_status'])
            if height['y_center'] is None:
                width = None
            else:
                result = adapter.width(record, replace(settings.ew(eye,height['y_center']), reference_phase_ui=phase))
                widths.append(asdict(result))
                width = next(r for r in result.rows if r['estimate_type']==kind)
            good = valid and height['EH']>0 and width is not None and width['EW_full_ui'] is not None and width['tail_support_status']=='supported' and width['status']=='available'
            reason = 'Amplitude section unavailable' if width is None else width['status']+'; '+width['tail_support_status']
            if height['EH'] is not None and height['EH']<=0:
                reason='Amplitude eye closed; timing boundaries retained as diagnostics only'
            elif not valid:
                reason='Amplitude slice unsupported: '+height['status']+'; '+height['tail_support_status']
            for unit, suffix in (('UI','ui'),('s','seconds')):
                for name, key in (('EW','EW_full'),('independent_width','EW_full'),('independent_center','timing_center')):
                    add(eye,name,kind,unit,width[key+'_'+suffix] if width else None,good,reason)
            geom = geometry(width['ell_ui'] if good else None,width['r_ui'] if good else None,phase,capture.symbol_period_s)
            for name, key in (('left_margin','left_margin_ui'),('right_margin','right_margin_ui'),
                              ('symmetric_width','signed_symmetric_width_ui'),('timing_skew_from_shared','timing_offset_ui')):
                add(eye,name,kind,'UI',geom[key],good and sp.status=='converged',
                    reason if not good else 'Shared phase not converged: '+sp.status)
    record.shared_phase_result, record.shared_phase_settings = sp, sp.settings
    timing = None
    stage_errors = {}
    if sp.status=='converged':
        try:
            timing=asdict(compute_eye_timing(record))
        except (ValueError,RuntimeError,FloatingPointError) as exc:
            stage_errors['eye_timing']=str(exc)
    samples, _ = adapter.populations(phase-.5)
    levels = summarize_levels(samples,capture.amplitude_unit)
    empirical = [r for r in eh.rows if r['estimate_type']=='empirical']
    try:
        amplitude_eyes, signal = moment_metrics(levels,empirical,unit=capture.amplitude_unit)
    except (ValueError,RuntimeError,FloatingPointError) as exc:
        amplitude_eyes,signal=[],dict(status='unavailable',reason=str(exc))
        stage_errors['amplitude_moments']=str(exc)
    # Deduplicate Task 1 rows when both reporting methods are requested.
    rows = list({(r['eye_id'],r['metric'],r['method'],r['unit']):r for r in rows}.values())
    for row in rows:
        row['is_selected_center_eye']=row['eye_id']==sp.center_eye_id
        row['reference']='Channel-local shared phase' if sp.status=='converged' else 'Declared initial nominal slice; shared phase unavailable'
    return dict(signature=record.run_id, status='complete', metadata=metadata(capture), settings=asdict(settings),
                center_eye_id=sp.center_eye_id, shared_phase=asdict(sp), eye_timing=timing,
                metrics=rows, amplitude=asdict(eh), widths=widths, level_statistics=levels,
                amplitude_metrics=amplitude_eyes, signal_metrics=signal,
                stage_errors=stage_errors,
                slice_support=dict(nominal_records=len(adapter.records),accepted=sum(map(len,samples)),
                                   excluded=len(adapter.records)-sum(map(len,samples)),
                                   unsupported_nominal_labels=sum(not r['label_supported'] for r in adapter.records)),
                reference='No imported prescribed distribution; receiver-conditioned, not transmitted-label equivalence')


class AnalysisSession:
    def __init__(self, store):
        self.store = store
        self.settings = {key: ChannelSettings() for key in ('A','B')}
        self.results = {'A': None, 'B': None}
        self.status = {'A': 'not analyzed', 'B': 'not analyzed'}

    def invalidate(self, key):
        self.results[key] = None
        self.status[key] = 'stale; reanalyze' if self.store.channels[key] else 'no channel loaded'

    def configure(self, key, settings):
        if settings != self.settings[key]:
            self.settings[key] = settings
            self.invalidate(key)

    def current(self, key):
        c, result = self.store.channels[key], self.results[key]
        if c is not None and result and result['signature']==signature(c,self.settings[key]):
            return result
        if result:
            self.status[key]='stale; reanalyze'
        return None

    def analyze(self, key):
        c, settings = self.store.channels[key], self.settings[key]
        if c is None:
            self.status[key] = 'unavailable: no channel loaded'
            return None
        stamp = signature(c,settings)
        try:
            result = analyze_capture(c,settings)
        except Exception as exc:
            result = dict(signature=stamp,status='failed',reason=str(exc),metrics=[],metadata=metadata(c),settings=asdict(settings))
        if self.store.channels[key] is c and self.settings[key] == settings:
            self.results[key] = result
            self.status[key] = result['status']+(': '+result.get('reason','') if result.get('reason') else '')
        return result
