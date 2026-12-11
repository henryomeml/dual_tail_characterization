"""Selected-run empirical shared-phase controls using the existing worker."""
from dataclasses import asdict,replace
import tkinter as tk
from tkinter import ttk
from .shared_phase import SharedPhaseSettings
from .shared_phase_plotting import current_shared_phase
from .gui_widgets import DataTable,ScrollFrame


class SharedPhasePanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent);self.app=app;self.loading=False;self.dirty=False
        self.variables={k:tk.StringVar(value=str(v)) for k,v in asdict(SharedPhaseSettings()).items()}
        scroll=ScrollFrame(self);scroll.canvas.configure(height=190);scroll.pack(fill='x')
        labels=dict(alpha_lower='EH lower level: upper-tail probability',alpha_upper='EH upper level: lower-tail probability',alpha_left='EW left edge: upper-tail probability',alpha_right='EW right edge: lower-tail probability',initial_phase_ui='Initial common-clock phase (UI)',amplitude_midpoint_tolerance='Amplitude tolerance / nominal adjacent spacing',phase_tolerance_ui='Phase tolerance (UI)',max_iterations='Maximum midpoint updates')
        for row,(key,var) in enumerate(self.variables.items()):
            ttk.Label(scroll.body,text=labels.get(key,key.replace('_',' ').title())).grid(row=row,column=0,sticky='w',padx=4,pady=2)
            ttk.Entry(scroll.body,textvariable=var).grid(row=row,column=1,sticky='ew');var.trace_add('write',self.changed)
        scroll.body.columnconfigure(1,weight=1)
        ttk.Label(self,text='Estimator: empirical (NumPy linear). Common phase [0.5,1.5) UI; display offset is separate.',wraplength=500).pack(fill='x',padx=4)
        ttk.Button(self,text='Refine shared phase',command=self.compute).pack(fill='x',padx=4,pady=3)
        ttk.Button(self,text='Show phase / EH iteration diagnostic',command=lambda:app.change_view('Shared Phase')).pack(fill='x',padx=4)
        ttk.Button(self,text='Compute eye timing geometry',command=self.compute_timing).pack(fill='x',padx=4,pady=3)
        ttk.Button(self,text='Show eye center offsets',command=lambda:app.change_view('Eye Center Offsets')).pack(fill='x',padx=4)
        ttk.Button(self,text='Dual-tail eye-opening overlay',command=lambda:app.change_view('Dual-tail eye-opening overlay')).pack(fill='x',padx=4,pady=3)
        self.status=tk.StringVar(value='Select a saved continuous waveform. Refinement does not regenerate it.')
        ttk.Label(self,textvariable=self.status,wraplength=500).pack(fill='x',padx=4,pady=4)
        tabs=ttk.Notebook(self);tabs.pack(fill='both',expand=True)
        self.iterations=DataTable(tabs);tabs.add(self.iterations,text='Iterations')
        self.eyes=DataTable(tabs);tabs.add(self.eyes,text='Initial / final eyes')
        self.geometry=DataTable(tabs);tabs.add(self.geometry,text='Eye timing geometry')
        self.skew=DataTable(tabs);tabs.add(self.skew,text='Pairwise timing offsets')
        self.spread=tk.StringVar();ttk.Label(self,textvariable=self.spread,wraplength=500).pack(fill='x')

    def settings(self):
        raw={k:(int(v.get()) if k in ('max_iterations','min_accepted') else float(v.get())) for k,v in self.variables.items()}
        return SharedPhaseSettings(**raw)

    def changed(self,*args):
        if self.loading:return
        self.dirty=True;self.status.set('Shared-phase settings changed: result stale. Recompute on the selected saved run.')
        record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:self.app.controller.records[record.run_id]=replace(record,shared_phase_result=None,eye_timing_result=None,amplitude_result=None)
        self.iterations.set_rows([dict(status='stale')]);self.eyes.set_rows([]);self.geometry.set_rows([]);self.skew.set_rows([]);self.spread.set('Eye timing geometry stale; recompute shared phase first')
        self.app.amplitude_panel.refresh()

    def load(self,record):
        self.loading=True
        for k,v in asdict(record.shared_phase_settings or SharedPhaseSettings()).items():self.variables[k].set(v)
        self.loading=False;self.dirty=False;self.refresh()

    def apply(self):
        settings=self.settings();record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:self.app.controller.set_shared_phase_settings(record.run_id,settings)
        self.dirty=False;return settings

    def compute(self):
        try:
            self.app.controller.refine_shared_phase_selected(self.apply());self.status.set('Refining saved waveform on worker; draft generator settings are not used.');self.app._update_busy()
        except (ValueError,RuntimeError) as exc:self.status.set(str(exc))

    def compute_timing(self):
        try:
            if self.dirty:self.apply()
            self.app.controller.compute_eye_timing_selected();self.status.set('Computing geometry on worker');self.app._update_busy()
        except (ValueError,RuntimeError) as exc:self.status.set(str(exc))

    def refresh(self):
        from .eye_timing import current_eye_timing
        selected=self.app.controller.records.get(self.app.controller.selected_id)
        timing=current_eye_timing(selected) if selected else None
        priority=['eye_id','decision_amplitude','ell_ui','r_ui','independent_center_ui','full_width_ui','left_margin_ui','right_margin_ui','signed_symmetric_width_ui','available_symmetric_width_ui','timing_offset_ui','status','diagnostic_only']
        self.geometry.set_rows(list(timing.rows) if timing else [],columns=priority+[k for k in timing.rows[0] if k not in priority] if timing and timing.rows else priority)
        matrix=[dict(eye_i=r['eye_id'],**{f"eye_{v['eye_j']}_offset_ui":v['timing_offset_ui'] for v in timing.skew if v['eye_i']==r['eye_id']}) for r in timing.rows] if timing else []
        self.skew.set_rows(matrix)
        self.spread.set(f"Complete-device center spread: {timing.center_spread_ui} UI; {timing.center_spread_ps} ps. {timing.status}" if timing else "Eye timing geometry unavailable/stale")
        if self.dirty:return
        record=self.app.controller.records.get(self.app.controller.selected_id);result=current_shared_phase(record) if record else None
        if result is None:
            self.iterations.set_rows([]);self.eyes.set_rows([])
            self.status.set('Refinement unavailable/stale: select a continuous run and refine. '+(record.error or '' if record else ''))
            return
        iteration_columns=['iteration','phase_ui','amplitude_midpoint','amplitude_lower','amplitude_upper','EH','ell_ui','r_ui','phase_change_ui','amplitude_midpoint_change','midpoint_residual_ui','population_quality','status']
        eye_columns=['stage','eye_id','common_phase_ui','lower_boundary','upper_boundary','EH','y_center','is_center','is_minimum','refinement_status','lower_sample_count','upper_sample_count','tail_support_status']
        self.iterations.set_rows(list(result.iterations),columns=iteration_columns+[k for k in result.iterations[0] if k not in iteration_columns] if result.iterations else iteration_columns)
        self.eyes.set_rows(list(result.eyes),columns=eye_columns+[k for k in result.eyes[0] if k not in eye_columns] if result.eyes else eye_columns)
        self.status.set(f'Run {record.run_id[:8]}: {result.status}; center {result.center_eye_id}, final minimum {result.final_min_eye_id}; phase {result.initial_phase_ui:g} -> {result.final_phase_ui}; updates {result.iteration_count}; fresh residual {result.final_midpoint_residual_ui} UI. {result.reason}')
