"""Small fixed-phase EH panel; calculations run on the existing worker."""
from dataclasses import asdict
import tkinter as tk
from tkinter import ttk
from .eye_height import EHSettings
from .gui_widgets import DataTable


class EyeHeightPanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent);self.app=app;self.loading=False;self.dirty=False
        defaults=asdict(EHSettings())
        self.variables={key:tk.StringVar(value=','.join(map(str,value)) if key=='component_counts' else str(value)) for key,value in defaults.items()}
        controls=ttk.Frame(self);controls.pack(fill='x')
        labels=dict(phase_ui='Measurement phase after boundary (UI)',alpha_lower='Lower-level upper-tail α',alpha_upper='Upper-level lower-tail α',conditioning='Transmitted-label conditioning',component_counts='Fit K (one or comma-separated per level)',variance_floor='Fit variance floor (amplitude²)',fit_seed='Fit seed',max_iterations='Fit maximum iterations',fit_tolerance='Mean log-likelihood tolerance',min_tail_observations='Weak-support threshold N×α')
        for row,(key,var) in enumerate(self.variables.items()):
            ttk.Label(controls,text=labels[key]).grid(row=row,column=0,sticky='w',padx=4,pady=2)
            if key=='conditioning':widget=ttk.Combobox(controls,textvariable=var,values=('symbol','start','end'),state='readonly')
            else:widget=ttk.Entry(controls,textvariable=var)
            widget.grid(row=row,column=1,sticky='ew',padx=4)
            var.trace_add('write',self.changed)
        controls.columnconfigure(1,weight=1)
        ttk.Button(self,text='Compute EH for selected saved run',command=self.compute).pack(fill='x',padx=4,pady=3)
        ttk.Button(self,text='Show Eye Height analysis plot',command=lambda:app.change_view('Eye Height')).pack(fill='x',padx=4)
        ttk.Checkbutton(self,text='Overlay empirical EH on 1UI / 2UI view',variable=app.plot_vars['eh_overlay']).pack(anchor='w',padx=4)
        self.status=tk.StringVar(value='Select a completed run and compute EH. Display phase does not change the measurement phase.')
        ttk.Label(self,textvariable=self.status,wraplength=500).pack(fill='x',padx=4,pady=3)
        self.table=DataTable(self);self.table.pack(fill='both',expand=True)

    def settings(self):
        raw={k:v.get() for k,v in self.variables.items()}
        for k in ('fit_seed','max_iterations'):raw[k]=int(raw[k])
        raw['component_counts']=tuple(int(k.strip()) for k in raw['component_counts'].split(','))
        for k in raw.keys()-{'conditioning','component_counts','fit_seed','max_iterations'}:raw[k]=float(raw[k])
        return EHSettings(**raw)

    def changed(self,*args):
        if self.loading:return
        self.dirty=True;self.status.set('STALE measurement controls — compute EH or export to apply them. Renderer changes never recompute EH.')
        self.table.set_rows([dict(status='stale',reason='measurement settings changed')])
        # Discard cached result immediately; invalid edits must not look current.
        record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:
            from dataclasses import replace
            self.app.controller.records[record.run_id]=replace(record,eh_result=None,ew_result=None)

    def load(self,record):
        self.loading=True
        for key,value in asdict(record.eh_settings or EHSettings()).items():
            self.variables[key].set(','.join(map(str,value)) if key=='component_counts' else str(value))
        self.loading=False;self.dirty=False;self.refresh()

    def apply(self):
        settings=self.settings()
        record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:
            if record.data and record.data.waveform is None and settings.conditioning=='symbol':
                raise ValueError('Independent lanes: choose an explicit phase and start/end label conditioning in Eye Height.')
            self.app.controller.set_eh_settings(record.run_id,settings)
        self.dirty=False
        return settings

    def compute(self):
        try:
            settings=self.apply();self.app.controller.analyze_selected(settings)
            self.status.set('Computing selected saved waveform; no generation or rendering inputs used.')
            self.app._update_busy()
        except (ValueError,RuntimeError) as exc:self.status.set(str(exc))

    def refresh(self):
        record=self.app.controller.records.get(self.app.controller.selected_id)
        if self.dirty:return
        if record is None or record.eh_result is None:
            self.table.set_rows([dict(status='unavailable',reason=record.error if record and record.error else 'Compute EH; no placeholder zeros')]);return
        self.table.set_rows(list(record.eh_result.rows))
        settings=record.eh_result.settings
        from .eye_height_plotting import slice_coordinate
        coordinate=slice_coordinate(record,record.plot_settings)
        display=f' · displayed slice {coordinate:g} UI' if coordinate is not None else ''
        self.status.set(f'Run {record.run_id[:8]} · clock phase {settings.phase_ui:g} UI after boundary{display} · α={settings.alpha_lower:g}/{settings.alpha_upper:g}; signed amplitude EH. Weak tails are flagged; these targets are not BER/SER.')
