"""Numerical import/display workspace with independent Part 2 analysis controls."""
import tkinter as tk
import csv
import textwrap
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.colors import LogNorm
from .gui_widgets import ScrollFrame
from .numerical_channels import (ChannelStore, read_table, build_capture, eye_histogram,
                                 positive, TIME_UNITS, RATE_UNITS, STRUCTURES)


class ImportDialog(tk.Toplevel):
    def __init__(self, parent, key, accept, existing=None):
        super().__init__(parent)
        self.title(f'Channel {key} — preview and accept numerical import')
        self.geometry('760x780')
        self.accept_callback = accept
        self.table = None
        self.path = None
        self.vars = {}
        scroll = ScrollFrame(self)
        scroll.pack(fill='both', expand=True)
        body = scroll.body
        def field(key, label, value='', choices=None):
            row = len(self.vars)
            ttk.Label(body, text=label).grid(row=row, column=0, sticky='w', padx=6, pady=3)
            var = self.vars[key] = tk.StringVar(value=value)
            widget = (ttk.Combobox(body, textvariable=var, values=choices, state='readonly')
                      if choices else ttk.Entry(body, textvariable=var))
            widget.grid(row=row, column=1, sticky='ew', padx=6)
            return widget
        field('name', 'Channel name', existing.name if existing else f'Channel {key}')
        field('wavelength_label', 'Optional wavelength label', existing.wavelength_label if existing else '')
        field('wavelength_nm', 'Optional numerical wavelength (nm)',
              str(existing.wavelength_nm) if existing and existing.wavelength_nm else '')
        field('delimiter', 'Delimiter', 'auto', ('auto', 'comma', 'tab', 'semicolon', 'pipe', 'whitespace'))
        field('header', 'First row contains column names', 'Yes', ('Yes', 'No'))
        self.columns = {}
        for key, label in [('amplitude_column', 'Amplitude column (required)'), ('time_column', 'Time column'),
                           ('segment_column', 'Segment ID column (multiple segments)')]:
            self.columns[key] = field(key, label, '(none)', ('(none)',))
        field('time_unit', 'Time / sampling interval unit', 's', tuple(TIME_UNITS))
        field('amplitude_unit', 'Amplitude unit', 'V')
        field('sample_interval', 'Sampling interval (if no time column)')
        field('sample_rate_hz', 'OR sample rate (Hz; if no time column)')
        field('structure', 'Capture structure (choose explicitly)', 'Choose…', STRUCTURES)
        field('time_basis', 'Segment time coordinates', 'Local to each segment',
              ('Local to each segment', 'Acquisition time base'))
        field('symbol_mode', 'Authoritative symbol timing', 'Symbol rate', ('Symbol rate', 'Symbol period'))
        field('symbol_value', 'Symbol rate or period (required)')
        field('rate_unit', 'Symbol-rate unit', 'GBaud', tuple(RATE_UNITS))
        field('period_unit', 'Symbol-period unit', 'ps', tuple(TIME_UNITS))
        field('pam_order', 'PAM order', '4')
        field('reference_ui', 'Nominal folding phase offset (UI)', '0')
        row = len(self.vars)
        self.timing = tk.StringVar(value='No recovered clock: user-declared nominal folding reference.')
        ttk.Label(body, textvariable=self.timing, wraplength=680).grid(row=row, column=0, columnspan=2, sticky='w', padx=6)
        row += 1
        ttk.Button(body, text='Choose / reread CSV or TXT…', command=self.choose).grid(row=row, column=0, columnspan=2, pady=8)
        self.summary = tk.StringVar(value='Choose a file. Preview is not accepted until validation succeeds.')
        ttk.Label(body, textvariable=self.summary, wraplength=680).grid(row=row+1, column=0, columnspan=2, sticky='w', padx=6)
        self.preview = tk.Text(body, height=7, width=80, wrap='none', state='disabled')
        self.preview.grid(row=row+2, column=0, columnspan=2, padx=6, pady=6)
        body.columnconfigure(1, weight=1)
        buttons = ttk.Frame(self)
        buttons.pack(fill='x')
        ttk.Button(buttons, text='Accept validated import', command=self.commit).pack(side='right', padx=8, pady=8)
        ttk.Button(buttons, text='Cancel', command=self.destroy).pack(side='right')
        for key in ('symbol_mode', 'symbol_value', 'rate_unit', 'period_unit'):
            self.vars[key].trace_add('write', self.update_timing)

    def update_timing(self, *args):
        try:
            period = self.period()
            self.timing.set(f'Symbol rate = {1/period:.8g} Baud; UI = {period:.8g} s. '
                            'Nominal folding reference only; no clock recovery.')
        except ValueError:
            self.timing.set('Enter finite positive symbol timing; bit rate is not used.')

    def period(self):
        value = positive(self.vars['symbol_value'].get(), 'Symbol timing')
        if self.vars['symbol_mode'].get() == 'Symbol rate':
            return 1/(value*RATE_UNITS[self.vars['rate_unit'].get()])
        return value*TIME_UNITS[self.vars['period_unit'].get()]

    def choose(self):
        path = filedialog.askopenfilename(parent=self, title='Choose numerical channel data',
                                        filetypes=[('Numerical tables', '*.csv *.txt'), ('All files', '*.*')])
        if not path:
            return
        delimiters = {'comma': ',', 'tab': '\t', 'semicolon': ';', 'pipe': '|'}
        try:
            table = read_table(path, delimiters.get(self.vars['delimiter'].get(), self.vars['delimiter'].get()),
                               self.vars['header'].get() == 'Yes')
        except (ValueError, OSError, UnicodeError, csv.Error) as exc:
            # A failed replacement never changes the accepted channel.
            messagebox.showerror('Cannot read table', str(exc), parent=self)
            return
        self.table, self.path = table, path
        self.loaded_format = (self.vars['delimiter'].get(), self.vars['header'].get())
        for key, box in self.columns.items():
            box.configure(values=('(none)',)+table.columns)
            self.vars[key].set('(none)')
        self.vars['amplitude_column'].set(table.columns[-1])
        if len(table.columns) >= 2:
            self.vars['time_column'].set(table.columns[0])
        self.summary.set(f'{Path(path).name}: {len(table.rows):,} samples; columns: '+', '.join(table.columns))
        self.preview.configure(state='normal')
        self.preview.delete('1.0', 'end')
        self.preview.insert('end', '\t'.join(table.columns)+'\n'+'\n'.join('\t'.join(row) for row in table.rows[:8]))
        self.preview.configure(state='disabled')

    def commit(self):
        try:
            if self.table is None:
                raise ValueError('Choose a file and inspect its numerical preview first.')
            if self.loaded_format != (self.vars['delimiter'].get(), self.vars['header'].get()):
                raise ValueError('Delimiter/header changed. Choose / reread the file to refresh its preview.')
            args = {k: self.vars[k].get() for k in ('name', 'wavelength_label', 'wavelength_nm', 'amplitude_unit',
                     'time_unit', 'structure', 'time_basis', 'pam_order', 'reference_ui', 'sample_interval', 'sample_rate_hz')}
            args.update({key: None if self.vars[key].get() == '(none)' else self.vars[key].get() for key in self.columns})
            capture = build_capture(self.table, symbol_period_s=self.period(), **args)
        except (ValueError, OSError) as exc:
            messagebox.showerror('Invalid capture', str(exc), parent=self)
            return
        self.accept_callback(capture)
        self.destroy()


class TwoChannelWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title('Two-Channel Import — numerical samples (Part 1)')
        self.geometry('1300x850')
        self.store = ChannelStore()
        self.relationship = tk.StringVar(value=self.store.relationship)
        ttk.Label(self, text='Channel relationship (no automatic alignment or resampling)').pack(anchor='w', padx=8)
        relation = ttk.Combobox(self, textvariable=self.relationship, state='readonly', values=(
            'Separate or synchronization unknown', 'Simultaneous capture with a shared time reference'))
        relation.pack(fill='x', padx=8, pady=4)
        relation.bind('<<ComboboxSelected>>', lambda e: setattr(self.store, 'relationship', self.relationship.get()))
        self.panes = ttk.Frame(self)
        self.panes.pack(fill='both', expand=True)
        self.panel_frames = []
        self.stacked = None
        self.views = {}
        for key in ('A', 'B'):
            pane = ttk.LabelFrame(self.panes, text=f'Channel {key}')
            self.panel_frames.append(pane)
            controls = ttk.Frame(pane)
            controls.pack(fill='x')
            ttk.Button(controls, text='Load / replace…', command=lambda k=key: self.open_import(k)).pack(side='left')
            ttk.Button(controls, text='Clear', command=lambda k=key: self.set_capture(k, None)).pack(side='left')
            width = tk.StringVar(value='1')
            box = ttk.Combobox(controls, textvariable=width, values=('1', '2'), state='readonly', width=3)
            box.pack(side='left', padx=4)
            ttk.Label(controls, text='UI eye').pack(side='left')
            segment = tk.StringVar(value='0')
            segbox = ttk.Combobox(controls, textvariable=segment, values=('0',), state='readonly', width=6)
            segbox.pack(side='left')
            ttk.Label(controls, text='Segment').pack(side='left')
            summary = tk.StringVar()
            ttk.Label(pane, textvariable=summary, wraplength=540, justify='left').pack(fill='x', padx=6, pady=5)
            fig = Figure(figsize=(5.6, 6), dpi=100)
            canvas = FigureCanvasTkAgg(fig, master=pane)
            NavigationToolbar2Tk(canvas, pane).pack(side='bottom', fill='x')
            canvas.get_tk_widget().pack(fill='both', expand=True)
            self.views[key] = dict(fig=fig, canvas=canvas, summary=summary, width=width, segment=segment, segbox=segbox)
            box.bind('<<ComboboxSelected>>', lambda e, k=key: self.redraw(k))
            segbox.bind('<<ComboboxSelected>>', lambda e, k=key: self.redraw(k))
            self.redraw(key)
        from .channel_analysis_gui import AnalysisControls
        self.analysis = AnalysisControls(self)
        self.bind('<Configure>', self.resize)
        self.arrange(False)

    def resize(self, event):
        if event.widget is self:
            self.arrange(event.width < 1000)

    def arrange(self, stacked):
        if self.stacked == stacked:
            return
        self.stacked = stacked
        for i in range(2):
            self.panes.columnconfigure(i, weight=1 if not stacked or i == 0 else 0, uniform='channels')
            self.panes.rowconfigure(i, weight=1 if stacked or i == 0 else 0)
        for i, pane in enumerate(self.panel_frames):
            pane.grid(row=i if stacked else 0, column=0 if stacked else i, sticky='nsew', padx=4)

    def open_import(self, key):
        ImportDialog(self, key, lambda capture: self.set_capture(key, capture), self.store.channels[key])

    def set_capture(self, key, capture):
        self.store.replace(key, capture)
        if hasattr(self, "analysis"):
            self.analysis.session.invalidate(key)
            self.analysis.refresh()
        view = self.views[key]
        view['segment'].set('0')
        view['segbox'].configure(values=tuple(map(str, range(len(capture.segments)))) if capture else ('0',))
        self.redraw(key)

    def redraw(self, key):
        view = self.views[key]
        fig = view['fig']
        fig.clear()
        capture = self.store.channels[key]
        wave, eye = fig.subplots(2, 1)
        if capture is None:
            view['summary'].set(f'Channel {key}: empty; load a CSV or delimited TXT file.')
            for ax in (wave, eye):
                ax.text(.5, .5, 'No imported data', transform=ax.transAxes, ha='center')
        else:
            start, stop = capture.segments[int(view['segment'].get())]
            indices = np.linspace(start, stop-1, min(stop-start, 10000), dtype=int)
            wave.plot(capture.time[indices], capture.amplitude[indices], color='black', lw=.7)
            wave.set(xlabel=f'Time ({capture.time_unit})', ylabel=f'Amplitude ({capture.amplitude_unit})',
                     title=f'{capture.name} — waveform (up to 10,000 preview points)')
            try:
                counts, x, y = eye_histogram(capture, int(view['width'].get()))
                im = eye.imshow(np.ma.masked_equal(counts.T, 0), origin='lower', aspect='auto', cmap='gray_r',
                                extent=(x[0], x[-1], y[0], y[-1]), interpolation='nearest',
                                norm=LogNorm(vmin=1, vmax=max(2, counts.max())))
                fig.colorbar(im, ax=eye, label='Sample density (count; log display)')
                eye.set(xlabel='Eye phase (UI)', ylabel=f'Amplitude ({capture.amplitude_unit})',
                        title=f'{view["width"].get()}UI — nominal folding reference')
            except ValueError as exc:
                eye.text(.5, .5, textwrap.fill(str(exc), 42), transform=eye.transAxes,
                         ha='center', va='center')
            wavelength = capture.wavelength_label
            if capture.wavelength_nm is not None:
                wavelength += f' {capture.wavelength_nm:g} nm'
            view['summary'].set(f'{capture.name} | {wavelength or "No wavelength declared"}\n'
                f'{Path(capture.source).name} | {len(capture.time):,} samples | {len(capture.segments)} segment(s)\n'
                f'{capture.structure}; {capture.time_basis}; PAM{capture.pam_order}\n'
                f'Rs={1/capture.symbol_period_s:.8g} Baud; UI={capture.symbol_period_s:.8g} s; '
                f'phase={capture.reference_ui:g} UI\nColumns: {", ".join(capture.columns)}')
        if capture is not None and hasattr(self, 'analysis'):
            result = self.analysis.session.current(key)
            if result and result.get('amplitude'):
                shared = result['shared_phase']
                phase = shared['final_phase_ui'] if shared['status']=='converged' else result['settings']['initial_phase_ui']
                # Existing common-clock coordinate maps to source symbol phase minus .5.
                eye.axvline((phase-.5) % int(view['width'].get()), color='black', ls='--', lw=.8)
                for row in result['amplitude']['rows']:
                    if row['estimate_type'] not in ('empirical','fitted') or row['status']!='available' or row['tail_support_status']!='supported':
                        continue
                    if result['settings']['method'] not in ('both', row['estimate_type']):
                        continue
                    style = '-' if row['estimate_type']=='empirical' else ':'
                    for name in ('lower_boundary','upper_boundary'):
                        if row[name] is not None:
                            eye.axhline(row[name],color='black',ls=style,lw=.6)
        fig.tight_layout(pad=1.4)
        view['canvas'].draw_idle()
