"""Transactional mixture editor: row Apply updates draft; final Apply commits it."""
import copy
import tkinter as tk
from tkinter import ttk,messagebox
from .gui_widgets import DataTable,RecordDialog
from .endpoint_mixtures import grouped
from .experiment_config import ExperimentConfig,number


class LevelComponentEditor(tk.Toplevel):
    def __init__(self,parent,snapshot,commit):
        super().__init__(parent);self.snapshot=snapshot;self.commit=commit
        self.title('Level Components — draft');self.geometry('780x520');self.transient(parent);self.grab_set()
        self.rows=copy.deepcopy([row for group in grouped(snapshot) for row in group])
        ttk.Label(self,text='Components define endpoint distributions. Level Properties means remain nominal references.\nWeights must sum to 1 per level. Row Apply edits this draft; Apply Components commits it.\nAmplitude-domain between/within-component variance controls; no timing jitter or physical DJ attribution.',wraplength=740).pack(fill='x',padx=8,pady=6)
        self.table=DataTable(self,edit=self.edit,add=self.add,delete=self.delete);self.table.pack(fill='both',expand=True,padx=6)
        self.table.set_rows(self.rows)
        tools=ttk.Frame(self);tools.pack(fill='x',pady=8)
        ttk.Button(tools,text='Apply Components',command=self.apply).pack(side='right',padx=5)
        ttk.Button(tools,text='Cancel',command=self.destroy).pack(side='right')
        self.status=tk.StringVar(value='Draft only. Generate a new run after applying.');ttk.Label(self,textvariable=self.status).pack(fill='x',padx=8)

    def edit(self,index):
        def validate(raw):return {key:number(value,key,key in ('level_id','component_id')) for key,value in raw.items()}
        def save(row):self.rows[index]=row;self.table.set_rows(self.rows)
        RecordDialog(self,'Edit level component',self.rows[index],set(self.rows[index]),validate,save)

    def add(self):
        self.rows.append(dict(level_id=0,component_id=max((r['component_id'] for r in self.rows if r['level_id']==0),default=-1)+1,weight=0.,mean=0.,sigma=.1))
        self.table.set_rows(self.rows);self.edit(len(self.rows)-1)

    def delete(self):
        index=self.table.selected_index()
        if index is not None:self.rows.pop(index);self.table.set_rows(self.rows)

    def candidate(self):
        raw=self.snapshot.to_dict();raw['level_components']=copy.deepcopy(self.rows)
        return ExperimentConfig.parse(raw)

    def apply(self):
        try:self.commit(self.candidate());self.destroy()
        except ValueError as exc:self.status.set(str(exc));messagebox.showerror('Level mixture validation',str(exc),parent=self)
