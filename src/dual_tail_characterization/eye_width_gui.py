"""Per-run EW controls; saved numerical crossings are processed on the worker."""
from dataclasses import asdict,replace
import tkinter as tk
from tkinter import ttk
from .eye_width import EWSettings
from .eye_width_plotting import current_width
from .gui_widgets import DataTable,ScrollFrame


class EyeWidthPanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent);self.app=app;self.loading=False;self.dirty=False
        self.variables={k:(tk.BooleanVar(value=v) if isinstance(v,bool) else tk.StringVar(value='' if v is None else str(v))) for k,v in asdict(EWSettings()).items()}
        scroll=ScrollFrame(self);scroll.canvas.configure(height=210);scroll.pack(fill='x')
        choices=dict(amplitude_source=('eh','manual'),eh_estimator=('fitted','empirical','prescribed'),crossing_rule=('unique_half_open',))
        labels=dict(eye_id='Eye ID (-1 = all)',amplitude_source='Amplitude source',eh_estimator='Explicit EH estimator',manual_amplitude='Manual amplitude (run units)',reference_phase_ui='Fixed 2UI clock reference (UI)',variance_floor_ui2='Fit variance floor (UI²)',diagnostic_closed_eh='Allow diagnostic EW for closed EH')
        for row,(key,var) in enumerate(self.variables.items()):
            ttk.Label(scroll.body,text=labels.get(key,key.replace('_',' ').title())).grid(row=row,column=0,sticky='w',padx=4,pady=2)
            widget=ttk.Checkbutton(scroll.body,variable=var) if key=='diagnostic_closed_eh' else ttk.Combobox(scroll.body,textvariable=var,values=choices[key],state='readonly') if key in choices else ttk.Entry(scroll.body,textvariable=var)
            widget.grid(row=row,column=1,sticky='ew',padx=4);var.trace_add('write',self.changed)
        scroll.body.columnconfigure(1,weight=1)
        ttk.Button(self,text='Compute EW for selected saved run',command=self.compute).pack(fill='x',padx=4,pady=3)
        ttk.Button(self,text='Show crossing histograms / CDFs',command=lambda:app.change_view('Eye Width')).pack(fill='x',padx=4)
        bar=ttk.Frame(self);bar.pack(fill='x');ttk.Label(bar,text='Diagnostic plot eye (display only)').pack(side='left');ttk.Entry(bar,textvariable=app.plot_vars['ew_eye'],width=4).pack(side='left')
        ttk.Checkbutton(self,text='Overlay EW on 2UI eye',variable=app.plot_vars['ew_overlay']).pack(anchor='w')
        self.status=tk.StringVar(value='Compute EH first for its midpoint, or choose a manual amplitude.')
        ttk.Label(self,textvariable=self.status,wraplength=500).pack(fill='x',padx=4,pady=3)
        self.table=DataTable(self);self.table.pack(fill='both',expand=True)

    def settings(self):
        raw={k:v.get() for k,v in self.variables.items()}
        integers={'eye_id','left_components','right_components','fit_seed','max_iterations','min_accepted'}
        for k in integers:raw[k]=int(raw[k])
        for k in raw.keys()-integers-{'amplitude_source','eh_estimator','diagnostic_closed_eh','crossing_rule'}:raw[k]=None if k=='manual_amplitude' and not str(raw[k]).strip() else float(raw[k])
        return EWSettings(**raw)

    def changed(self,*args):
        if self.loading:return
        self.dirty=True;self.status.set('EW STALE: controls changed; compute again. No regeneration needed.')
        record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:self.app.controller.records[record.run_id]=replace(record,ew_result=None)
        self.table.set_rows([dict(status='stale')])

    def load(self,record):
        self.loading=True
        for k,v in asdict(record.ew_settings or EWSettings()).items():self.variables[k].set('' if v is None else v)
        self.loading=False;self.dirty=False;self.refresh()

    def apply(self):
        settings=self.settings();record=self.app.controller.records.get(self.app.controller.selected_id)
        if record:self.app.controller.set_ew_settings(record.run_id,settings)
        self.dirty=False;return settings

    def compute(self):
        try:
            settings=self.apply();self.app.controller.analyze_width_selected(settings)
            self.status.set('Extracting saved crossings on worker; display data are not used.');self.app._update_busy()
        except (ValueError,RuntimeError) as exc:self.status.set(str(exc))

    def refresh(self):
        if self.dirty:return
        record=self.app.controller.records.get(self.app.controller.selected_id);result=current_width(record) if record else None
        if result is None:
            self.status.set('EW unavailable / stale: compute for selected saved run. Use an available chosen EH midpoint, or manual amplitude.')
            self.table.set_rows([dict(status='unavailable / stale',reason=record.error if record else 'select a saved run')]);return
        priority=['eye_id','estimate_type','status','amplitude_section','ell_ui','r_ui','EW_full_ui','margin_left_ui','margin_right_ui','EW_common_ui','skew_from_reference_ui','EH_closure_status','left_accepted','right_accepted','left_exclusion_rate','right_exclusion_rate']
        columns=priority+[key for key in result.rows[0] if key not in priority] if result.rows else priority
        self.table.set_rows(list(result.rows),columns=columns)
        empirical=[r for r in result.rows if r['estimate_type']=='empirical'];available=sum(r['EW_full_ui'] is not None for r in empirical)
        self.status.set(f'Run {record.run_id[:8]} · {available}/{len(empirical)} empirical eye estimates available · reference {result.settings.reference_phase_ui:g} UI. Accepted-crossing conditional populations; see exclusions / EH closure. Timing-open does not establish amplitude-open.')
