"""Per-channel settings, asynchronous analyses and comparison/export controls."""
from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from .gui_widgets import ScrollFrame
from .channel_analysis import AnalysisSession, ChannelSettings
from .channel_comparison import comparison_rows, export_comparison


class AnalysisControls:
    def __init__(self, window):
        self.window=window
        self.session=AnalysisSession(window.store)
        self.pool=ThreadPoolExecutor(max_workers=2)
        self.pending={}
        self.comparison_tables=[]
        self.labels={k:tk.StringVar(value=f'{k}: not analyzed') for k in ('A','B')}
        bar=ttk.LabelFrame(window,text='Independent channel analysis — declared nominal-center receiver decisions')
        bar.pack(fill='x',padx=6,pady=4,before=window.panes)
        for i,key in enumerate(('A','B')):
            ttk.Button(bar,text=f'Analyze {key}',command=lambda k=key:self.start((k,))).grid(row=0,column=i*2)
            ttk.Button(bar,text=f'{key} analysis settings…',command=lambda k=key:self.settings(k)).grid(row=0,column=i*2+1)
            ttk.Label(bar,textvariable=self.labels[key],wraplength=550).grid(row=i+1,column=0,columnspan=7,sticky='w')
        ttk.Button(bar,text='Analyze both',command=lambda:self.start(('A','B'))).grid(row=0,column=4)
        ttk.Button(bar,text='Channel Comparison…',command=self.comparison).grid(row=0,column=5)
        ttk.Button(bar,text='Export comparison…',command=self.export).grid(row=0,column=6)
        self.timer=window.after(100,self.poll)
        window.bind('<Destroy>',self.destroy,add='+')

    def destroy(self,event):
        if event.widget is self.window:
            self.window.after_cancel(self.timer)
            self.pool.shutdown(wait=False,cancel_futures=True)

    def refresh(self):
        for key in ('A','B'):
            result=self.session.current(key)
            extra=''
            if result and result.get('shared_phase'):
                sp=result['shared_phase']
                extra=f"; center eye={sp['center_eye_id']}; shared phase={sp['final_phase_ui']} UI ({sp['status']})"
                invalid=[r for r in result['metrics'] if r['status']!='valid']
                extra+=f"; {len(result['metrics'])-len(invalid)}/{len(result['metrics'])} supported metrics"
                if invalid:
                    extra+='; '+invalid[0]['reason']
            self.labels[key].set(f'{key}: '+self.session.status[key]+extra)
        self.comparison_tables=[t for t in self.comparison_tables if t.winfo_exists()]
        for tree in self.comparison_tables:
            self.populate_comparison(tree)

    def start(self,keys):
        for key in keys:
            if key in self.pending:
                continue
            self.session.status[key]='analyzing'
            self.pending[key]=self.pool.submit(self.session.analyze,key)
        self.refresh()

    def poll(self):
        for key,future in list(self.pending.items()):
            if future.done():
                try:
                    future.result()
                except Exception as exc:
                    self.session.status[key]='failed: '+str(exc)
                del self.pending[key]
                self.refresh()
                self.window.redraw(key)
        self.timer=self.window.after(100,self.poll)

    def settings(self,key):
        dialog=tk.Toplevel(self.window)
        dialog.title(f'{key}: analysis settings (channel amplitude units, seconds/UI as labeled)')
        dialog.geometry('740x780')
        scroll=ScrollFrame(dialog);scroll.pack(fill='both',expand=True)
        ttk.Label(scroll.body,text='Levels: JSON list of nominal centers in this channel’s amplitude unit.\n'
                  'Labels use fixed nominal-center receiver decisions, not transmitted truth.\n'
                  'Task 1/2 retain the accepted empirical refinement; method selects reported EH/EW.\n'
                  'Slice: one linear-interpolated observation per UI, no averaging window.',wraplength=690).grid(row=0,column=0,columnspan=2)
        original=asdict(self.session.settings[key]);variables={}
        for row,(name,value) in enumerate(original.items(),1):
            ttk.Label(scroll.body,text=name).grid(row=row,column=0,sticky='w',padx=6,pady=3)
            var=variables[name]=tk.StringVar(value=json.dumps(value) if name=='levels' else str(value))
            widget=(ttk.Combobox(scroll.body,textvariable=var,values=('empirical','fitted','both'),state='readonly')
                    if name=='method' else ttk.Entry(scroll.body,textvariable=var))
            widget.grid(row=row,column=1,sticky='ew',padx=6)
        scroll.body.columnconfigure(1,weight=1)
        def apply():
            try:
                values={name:(tuple(json.loads(var.get())) if name=='levels' else type(original[name])(var.get()))
                        for name,var in variables.items()}
                settings=ChannelSettings(**values)
                capture=self.window.store.channels[key]
                if capture and len(settings.levels)!=capture.pam_order:
                    raise ValueError('Level count must match the imported PAM order.')
                self.session.configure(key,settings)
            except (ValueError,TypeError,json.JSONDecodeError) as exc:
                messagebox.showerror('Invalid analysis settings',str(exc),parent=dialog)
                return
            self.refresh();self.window.redraw(key);dialog.destroy()
        ttk.Button(dialog,text='Apply settings (invalidates only this channel)',command=apply).pack(pady=8)

    def comparison(self):
        top=tk.Toplevel(self.window);top.title('Channel Comparison — scalar B minus A; no delay inference')
        top.geometry('1250x650')
        columns=('eye_id','metric','method','unit','A_value','A_status','B_value','B_status','difference_B_minus_A','difference_reason')
        tree=ttk.Treeview(top,columns=columns,show='headings')
        for col in columns:
            tree.heading(col,text=col);tree.column(col,width=120,minwidth=80)
        horizontal=ttk.Scrollbar(top,orient='horizontal',command=tree.xview)
        vertical=ttk.Scrollbar(top,orient='vertical',command=tree.yview)
        tree.configure(xscrollcommand=horizontal.set,yscrollcommand=vertical.set)
        tree.grid(row=0,column=0,sticky='nsew');vertical.grid(row=0,column=1,sticky='ns')
        horizontal.grid(row=1,column=0,sticky='ew')
        top.rowconfigure(0,weight=1);top.columnconfigure(0,weight=1)
        self.comparison_tables.append(tree)
        self.populate_comparison(tree)

    def populate_comparison(self,tree):
        columns=tree['columns']
        tree.delete(*tree.get_children())
        for row in comparison_rows(self.session):
            reason=row['difference_reason']+'; A: '+row['A_reason']+'; B: '+row['B_reason']
            tree.insert('','end',values=[reason if c=='difference_reason' else '' if row[c] is None else row[c] for c in columns])

    def export_to(self,root):
        return export_comparison(self.session,root)

    def export(self):
        path=filedialog.askdirectory(parent=self.window,title='Choose output root (creates a fresh comparison subdirectory)',
                                      initialdir=str(Path('runs').resolve()))
        if not path:return
        try:
            output=self.export_to(path)
            messagebox.showinfo('Export complete',str(output),parent=self.window)
        except (ValueError,OSError) as exc:
            messagebox.showerror('Cannot export',str(exc),parent=self.window)
