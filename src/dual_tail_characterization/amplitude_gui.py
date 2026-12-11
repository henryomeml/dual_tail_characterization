"""Cached amplitude tables; measurements always use the saved-run worker."""
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from .gui_widgets import DataTable
from .amplitude_metrics import current_amplitude_metrics,DEFINITIONS,LINEARITY_SOURCE


def display_eye_rows(result):
    rows=[]
    for source in result.eyes:
        row=dict(source)
        for field in ('amplitude_Q','pair_SNR','pair_SNR_dB'):
            status=row[field+'_status']
            if status.startswith('positive_infinity'):row[field]='∞ ('+status.replace('_',' ')+')'
        rows.append(row)
    return rows


class AmplitudePanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent);self.app=app
        ttk.Button(self,text='Compute amplitude metrics',command=self.compute).pack(fill='x',padx=4,pady=4)
        ttk.Button(self,text='Metric definitions and measurement conventions',command=self.help).pack(fill='x',padx=4)
        self.status=tk.StringVar(value='Refine shared phase on a saved run first.')
        ttk.Label(self,textvariable=self.status,wraplength=500).pack(fill='x',padx=4,pady=4)
        tabs=ttk.Notebook(self);tabs.pack(fill='both',expand=True)
        self.eyes=DataTable(tabs);tabs.add(self.eyes,text='Per eye')
        self.levels=DataTable(tabs);tabs.add(self.levels,text='Per level')
        self.signal=DataTable(tabs);tabs.add(self.signal,text='Signal summary')

    def help(self):
        win=tk.Toplevel(self);win.title('Descriptive amplitude metric conventions');win.geometry('760x580')
        text=ScrolledText(win,wrap='word',font=('TkDefaultFont',11));text.pack(fill='both',expand=True)
        text.insert('end','\n\n'.join(k.replace('_',' ').title()+': '+v for k,v in DEFINITIONS.items())+'\n\nPrimary normalization source: '+LINEARITY_SOURCE)
        text.configure(state='disabled')

    def compute(self):
        try:
            if self.app.shared_phase_panel.dirty:self.app.shared_phase_panel.apply()
            self.app.controller.compute_amplitude_selected();self.status.set('Computing on saved-run worker');self.app._update_busy()
        except (ValueError,RuntimeError) as exc:self.status.set(str(exc))

    def refresh(self):
        r=self.app.controller.records.get(self.app.controller.selected_id);result=current_amplitude_metrics(r) if r else None
        if result is None:
            for table in (self.eyes,self.levels,self.signal):table.set_rows([])
            self.status.set('Amplitude metrics unavailable/stale. Refine shared phase, then compute.');return
        priority=['eye_id','EH','amplitude_Q','pair_SNR','pair_SNR_dB','tail_based_VEC_dB','amplitude_quantity','vec_log_factor','vec_convention','vec_formula_version','amplitude_Q_status','pair_SNR_status','VEC_status','status']
        self.eyes.set_rows(display_eye_rows(result),columns=priority+[k for k in result.eyes[0] if k not in priority])
        priority=['level_id','sample_count','mean','median','standard_deviation','variance','amplitude_unit','status']
        self.levels.set_rows(list(result.levels),columns=priority+[k for k in result.levels[0] if k not in priority])
        self.signal.set_rows([dict(metric=k,value=v) for k,v in result.signal.items()])
        self.status.set(f"Saved run {r.run_id[:8]}; shared phase {result.metadata['shared_phase_ui']:.9f} UI; full populations, ddof=0. VEC: {result.metadata.get('vec_convention','unavailable')}, factor {result.metadata.get('vec_log_factor')}. Descriptive only; no BER or standards-compliance conversion.")
