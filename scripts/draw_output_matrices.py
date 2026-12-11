"""Draw accepted Tasks 1-3 tables directly from saved JSON, without simulation."""
import argparse
import hashlib
import json
from pathlib import Path
import textwrap
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

FILES = ['shared_phase_analysis.json','eye_timing_analysis.json','amplitude_analysis.json','config.json']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=Path('runs/claim16_vec_v2/separated'))
    parser.add_argument('--output-dir',type=Path,default=Path('drawings/output_matrices_vec_v2'))
    parser.add_argument('--figure-start',type=int,default=None)
    args=parser.parse_args();run=args.run_dir.resolve();out=args.output_dir.resolve()
    if out==run or run in out.parents:
        parser.error('Place the drawing outputs outside the source run directory.')
    protected={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in run.rglob('*') if p.is_file()}
    data={n:json.loads((run/n).read_text()) for n in FILES}
    sp,tm,am,cfg=[data[n] for n in FILES]
    if 'vec_formula_version' not in am['metadata']:
        raise ValueError('Historical VEC convention: run scripts/correct_vec_reports.py into a separate directory before drawing updated matrices')
    phase=sp['final_phase_ui'];tails=['alpha_lower','alpha_upper','alpha_left','alpha_right']
    def close(a,b):
        assert np.isclose(a,b,rtol=0,atol=2e-13),(a,b)
    assert sp['status']=='converged'
    assert sp['run_id']==tm['run_id']==am['run_id']
    assert sp['source_signature']==tm['waveform_signature']==am['source_signature']
    phase_hash=hashlib.sha256(json.dumps(sp,sort_keys=True,allow_nan=False).encode()).hexdigest()
    assert tm['task1_signature']==am['task1_signature']==phase_hash
    close(phase,tm['task1_provenance']['shared_phase_ui']);close(phase,am['metadata']['shared_phase_ui'])
    for key in tails:
        assert sp['settings'][key]==tm['task1_provenance']['settings'][key]==am['metadata']['task1_settings'][key]==.01
    final={r['eye_id']:r for r in sp['eyes'] if r['stage']=='final'}
    centers={r['eye_id']:r['independent_center_ui'] for r in tm['rows']}
    for group in ['eyes','levels']:
        for r in am[group]:
            close(r['shared_phase_ui'],phase)
            assert r['source_signature']==sp['source_signature'] and r['task1_signature']==phase_hash
    for i,r in enumerate(tm['rows']):
        close(r['shared_phase_ui'],phase);close(r['decision_amplitude'],final[r['eye_id']]['y_center'])
        close(r['amplitude_EH'],final[r['eye_id']]['EH']);close(am['eyes'][i]['EH'],r['amplitude_EH'])
        for k in tails:assert r[k]==sp['settings'][k]
        close(r['full_width_ui'],r['r_ui']-r['ell_ui'])
        close(r['independent_center_ui'],(r['r_ui']+r['ell_ui'])/2)
        close(r['left_margin_ui'],phase-r['ell_ui']);close(r['right_margin_ui'],r['r_ui']-phase)
        close(r['signed_symmetric_width_ui'],2*min(r['left_margin_ui'],r['right_margin_ui']))
        close(r['available_symmetric_width_ui'],max(0,r['signed_symmetric_width_ui']))
        close(r['timing_offset_ui'],r['independent_center_ui']-phase)
        for edge in ['left','right']:
            assert r[edge+'_eligible']==r[edge+'_accepted']+r[edge+'_excluded']
            assert r[edge+'_excluded']==sum(r[edge+'_'+reason] for reason in ['missing','ambiguous','invalid_support'])
            close(r[edge+'_N_alpha'],r[edge+'_accepted']*sp['settings']['alpha_'+edge])
    for r in tm['skew']:
        close(r['timing_offset_ui'],centers[r['eye_i']]-centers[r['eye_j']])
        if r['eye_i']==r['eye_j']:assert r['timing_offset_ui']==0
        reverse=next(x for x in tm['skew'] if x['eye_i']==r['eye_j'] and x['eye_j']==r['eye_i'])
        close(r['timing_offset_ui'],-reverse['timing_offset_ui'])
    close(tm['center_spread_ui'],max(centers.values())-min(centers.values()))
    close(sp['final_midpoint_residual_ui'],sp['iterations'][-1]['midpoint_residual_ui'])
    for row in sp['iterations']:
        close(row['candidate_phase_ui'],(row['ell_ui']+row['r_ui'])/2)
        close(row['midpoint_residual_ui'],row['candidate_phase_ui']-row['phase_ui'])
    # Every display cell retains a precise JSON path, full value, and formatting rule.
    cells=[]
    def cell(file,path,fmt='.6f',status=None):
        value=data[file]
        for key in path:value=value[key]
        if value is None:
            display='Unavailable' if status is None else ('Infinity' if 'infinity' in status else 'Undefined')
        elif isinstance(value,str):display=value
        elif isinstance(value,bool):display=str(value)
        else:display=format(value,fmt)
        entry=dict(source_file=file,source_path=path,raw_value=value,format=fmt,display=display)
        cells.append(entry);return display
    S,T,A,C=FILES
    def rows(file,group,columns):
        return [[cell(file,[group,i,k],f) for k,f in columns] for i in range(len(data[file][group]))]
    def panel(title,headers,body,note='',widths=None):
        return dict(title=title,headers=headers,rows=body,note=note,widths=widths)
    sheets=[]
    def sheet(name,title,panels):sheets.append(dict(name=name,title=title,panels=panels))
    unit=am['metadata']['amplitude_unit']
    amp=[]
    for i,r in enumerate(am['eyes']):
        eye=r['eye_id'];idx=next(j for j,x in enumerate(sp['eyes']) if x['stage']=='final' and x['eye_id']==eye)
        amp.append([cell(A,['eyes',i,'eye_id'],'d'),cell(S,['eyes',idx,'y_center']),cell(A,['eyes',i,'EH']),cell(A,['eyes',i,'amplitude_Q'],'.4f',status=r['amplitude_Q_status'])])
    metrics=[]
    for i,r in enumerate(am['eyes']):
        metrics.append([cell(A,['eyes',i,'eye_id'],'d')]+[cell(A,['eyes',i,k],'.4f',r[status]) for k,status in [('pair_SNR','pair_SNR_status'),('pair_SNR_dB','pair_SNR_dB_status'),('tail_based_VEC_dB','VEC_status')]]+[cell(A,['eyes',i,'VEC_status'])])
    sheet('01_eye_amplitude','Eye amplitude',[
        panel('A  Opening and amplitude Q',['Eye ID',f'$y_i$ ({unit})',f'Signed EH\n({unit})','Amplitude Q\n(dimensionless)'],amp),
        panel('B  Pair metrics',['Eye ID','Pair SNR\n(linear)','Pair SNR\n(dB)','Tail-based\nVEC (dB)','VEC status'],metrics,
              'Quantity: '+cell(A,['metadata','amplitude_quantity'],'')+'; factor '+cell(A,['metadata','vec_log_factor'],'d')+'.\nConvention: '+cell(A,['metadata','vec_convention'],'')+'.\nFormula: '+cell(A,['metadata','vec_formula_version'],'')+'.\nAmplitude Q is not BER; tail-based VEC is descriptive, not compliance VEC.')])
    timing=[panel('A  Boundaries and independent centers',['Eye ID',r'$\ell_i$ (UI)',r'$r_i$ (UI)',r'$t_i$ (UI)',r'$W_i$ (UI)'],rows(T,'rows',[(k,'d' if k=='eye_id' else '.6f') for k in ['eye_id','ell_ui','r_ui','independent_center_ui','full_width_ui']])),
        panel('B  Shared-phase margins',['Eye ID','Left margin\n(UI)','Right margin\n(UI)','Signed symmetric\nwidth (UI)'],rows(T,'rows',[(k,'d' if k=='eye_id' else '.6f') for k in ['eye_id','left_margin_ui','right_margin_ui','signed_symmetric_width_ui']])),
        panel('C  Available width and timing offset',['Eye ID','Available symmetric\nwidth (UI)',r'$\Delta t_i$ (UI)','Status'],rows(T,'rows',[(k,'d' if k=='eye_id' else ('' if k=='status' else '.6f')) for k in ['eye_id','available_symmetric_width_ui','timing_offset_ui','status']]),'Signed width retains closure information; available width is clamped at zero.')]
    if cfg.get('symbol_period'):
        timing.append(panel('D  Separate physical-time view',['Eye ID',r'$\ell_i$ (ps)',r'$r_i$ (ps)',r'$t_i$ (ps)',r'$W_i$ (ps)'],rows(T,'rows',[(k,'d' if k=='eye_id' else '.4f') for k in ['eye_id','ell_ps','r_ps','independent_center_ps','full_width_ps']]),f"Symbol period: {cell(C,['symbol_period'],'.6e')} s. Principal timing tables use UI."))
    sheet('02_eye_timing','Eye timing matrix',timing[:2])
    sheet('02b_timing_widths','Eye timing widths and physical units',timing[2:])
    ids=list(centers)
    matrix=[]
    for i in ids:
        matrix.append([str(i)]+[cell(T,['skew',next(k for k,r in enumerate(tm['skew']) if r['eye_i']==i and r['eye_j']==j),'timing_offset_ui']) for j in ids])
    sheet('03_levels_and_offsets','Level statistics and pairwise timing',[
        panel('A  Full level populations',['Level ID','Count',f'Mean ({unit})',f'Median ({unit})',f'Std. dev. ({unit})'],rows(A,'levels',[(k,'d' if k in ['level_id','sample_count'] else '.6f') for k in ['level_id','sample_count','mean','median','standard_deviation']]),'One observation per valid labeled symbol at the shared phase; variance ddof = 0.'),
        panel(r'B  Pairwise offsets $S_{ij}=t_i-t_j$ (UI)',['Row eye ID']+[f'Column eye {i}' for i in ids],matrix,r'Center spread $S_{\mathrm{pp}}$ = '+cell(T,['center_spread_ui'])+' UI.\nOffsets are signed center differences, not statistical skewness.')])
    summary=[['Retained center eye',cell(S,['center_eye_id'],'d')],['Final minimum-EH eye',cell(S,['final_min_eye_id'],'d')],['Shared phase (UI)',cell(S,['final_phase_ui'])], [f'Outer-level span ({unit})',cell(A,['signal','outer_level_span'])],[f'Average spacing ({unit})',cell(A,['signal','average_adjacent_spacing'])],['Minimum normalized spacing',cell(A,['signal','minimum_normalized_level_spacing'])],['Endpoint-based PAM4 linearity',cell(A,['signal','endpoint_PAM4_linearity'])]]
    spacings=[[str(i),cell(A,['signal','adjacent_spacings',i]),cell(A,['signal','normalized_spacings',i])] for i in range(len(am['signal']['adjacent_spacings']))]
    sheet('04_signal_summary','Signal summary',[
        panel('A  Signal and linearity diagnostics',['Quantity','Saved result'],summary,'Linearity diagnostics are descriptive; neither is a standardized compliance measurement.',[.72,.28]),
        panel('B  Adjacent spacing',['Eye ID',f'Adjacent spacing ({unit})','Normalized spacing'],spacings,'Optical summaries unavailable for voltage data.')])
    level_quality=[[cell(A,['levels',i,'level_id'],'d'),cell(A,['levels',i,'sample_count'],'d')] for i in range(len(am['levels']))]
    quality=[];exclusions=[]
    for i,r in enumerate(tm['rows']):
        for edge in ['left','right']:
            quality.append([cell(T,['rows',i,'eye_id'],'d'),edge,cell(T,['rows',i,edge+'_eligible'],'d'),cell(T,['rows',i,edge+'_accepted'],'d'),cell(T,['rows',i,edge+'_N_alpha'],'.2f')])
            exclusions.append([cell(T,['rows',i,'eye_id'],'d'),edge]+[cell(T,['rows',i,edge+'_'+reason],'d') for reason in ['missing','ambiguous','invalid_support']])
    sheet('05_population_quality','Population quality',[
        panel('B  Timing populations',['Eye ID','Edge','Eligible','Accepted','Expected tail\ncount $N\u03b1$'],quality,'Expected tail count is accepted N times selected alpha; it is not an observed tail count.'),
        panel('C  Exclusions by reason',['Eye ID','Edge','Missing','Ambiguous','Invalid\nsupport'],exclusions)])
    support=[]
    for i,r in enumerate(tm['rows']):
        idx=next(j for j,x in enumerate(sp['eyes']) if x['stage']=='final' and x['eye_id']==r['eye_id'])
        support.append([cell(T,['rows',i,'eye_id'],'d'),cell(S,['eyes',idx,'tail_support_status']),cell(T,['rows',i,'tail_support_status']),cell(T,['rows',i,'left_quality_status']),cell(T,['rows',i,'right_quality_status'])])
    expected=[]
    for i,r in enumerate(tm['rows']):
        idx=next(j for j,x in enumerate(sp['eyes']) if x['stage']=='final' and x['eye_id']==r['eye_id'])
        expected.append([cell(T,['rows',i,'eye_id'],'d'),cell(S,['eyes',idx,'lower_N_alpha'],'.2f'),cell(S,['eyes',idx,'upper_N_alpha'],'.2f')])
    sheet('06_support','Tail support',[
        panel('A  Population support and edge quality',['Eye ID','Amplitude\ntail support','Timing\ntail support','Left edge\nquality','Right edge\nquality'],support),
        panel('B  Amplitude expected tail counts',['Eye ID','Lower level\nexpected $N\u03b1$','Upper level\nexpected $N\u03b1$'],expected,'Expected tail counts are not observed tail counts.\nFull-precision signatures and individual metric statuses are retained in source_metadata.json.')])
    hist=lambda cols: rows(S,'iterations',cols)
    sheet('07_refinement','Refinement history',[
        panel('A  Evaluated populations',['Update',r'Evaluated $t$'+'\n(UI)',f'Decision $y$\n({unit})',f'Signed EH\n({unit})'],hist([(k,'d' if k=='iteration' else ('.9f' if k=='phase_ui' else '.6f')) for k in ['iteration','phase_ui','amplitude_midpoint','EH']])),
        panel('B  Timing update',['Update',r'$\ell$ (UI)',r'$r$ (UI)','Candidate phase\n(UI)'],hist([(k,'d' if k=='iteration' else ('.9f' if k=='candidate_phase_ui' else '.6f')) for k in ['iteration','ell_ui','r_ui','candidate_phase_ui']])),
        panel('C  Changes and fresh residual',['Update','Phase change\n(UI)',f'Midpoint change\n({unit})','Fresh midpoint\nresidual (UI)','Status'],hist([(k,'d' if k=='iteration' else ('' if k=='status' else '.3e')) for k in ['iteration','phase_change_ui','amplitude_midpoint_change','midpoint_residual_ui','status']]),'Unavailable at update 0 means no preceding evaluation.\nCandidate phase is not the evaluated phase. Fresh residual = candidate minus evaluated phase.')])
    out.mkdir(parents=True,exist_ok=True)
    # Verify every display cell against its saved source, independently of table placement.
    for c in cells:
        value=data[c['source_file']]
        for key in c['source_path']:value=value[key]
        assert value==c['raw_value']
        if value is not None and not isinstance(value,(str,bool)):assert c['display']==format(value,c['format'])
    caption=[];layout_checks=[]
    with plt.rc_context({'font.family':'DejaVu Sans','font.size':11,'mathtext.fontset':'dejavusans','svg.fonttype':'none','pdf.fonttype':42}), PdfPages(out/'output_matrices_combined.pdf') as combined:
        for number,sheet_data in enumerate(sheets):
            fig=plt.figure(figsize=(7.5,10.5),dpi=150)
            title=sheet_data['title']
            if args.figure_start is not None:title=f'Fig. {args.figure_start+number}. '+title
            fig.text(.5/7.5,.965,title,fontsize=15,va='top')
            heading=f"Run: {sp['run_id']} | Shared phase: {phase:.9f} UI\nEmpirical linear quantiles | All four selected tails: 0.01"
            fig.text(.5/7.5,.92,heading,fontsize=11,va='top',linespacing=1.5)
            top=8.75;artists=[]
            for p in sheet_data['panels']:
                fig.text(.5/7.5,top/10.5,p['title'],fontsize=12,va='top');top-=.4
                headers=p['headers'];body=p['rows'];header_height=.65
                table_height=header_height+.34*len(body)
                ax=fig.add_axes([.5/7.5,(top-table_height)/10.5,6.5/7.5,table_height/10.5]);ax.axis('off')
                table=ax.table(cellText=body,colLabels=headers,cellLoc='right',loc='center',bbox=[0,0,1,1],colWidths=p['widths'])
                table.auto_set_font_size(False);table.set_fontsize(11)
                for (ri,ci),item in table.get_celld().items():
                    item.set_edgecolor('black');item.set_linewidth(.5);item.set_facecolor('white');item.PAD=.07
                    item.set_height((header_height if ri==0 else .34)/table_height)
                    if ri==0:item.set_text_props(ha='center',va='center',linespacing=1.2)
                    elif (ci==0 and headers[0]=='Quantity') or not any(ch.isdigit() for ch in body[ri-1][ci]):item.set_text_props(ha='left')
                    artists.append(item)
                top-=table_height+.18
                if p['note']:
                    lines=[]
                    for line in p['note'].splitlines():lines.extend(textwrap.wrap(line,73))
                    fig.text(.5/7.5,top/10.5,'\n'.join(lines),fontsize=11,va='top',linespacing=1.3)
                    top-=len(lines)*.21+.15
                top-=.22
            assert top>.4,(sheet_data['name'],top)
            fig.text(.5/7.5,.035,'Stored values; rounding for display only. Unavailable = no defined saved\nvalue. Infinity = positive-infinity status. Closed/invalid outcomes\nretain their saved statuses.',fontsize=11,linespacing=1.3)
            fig.canvas.draw();renderer=fig.canvas.get_renderer()
            for item in artists:
                text=item.get_text();box=text.get_window_extent(renderer);bounds=item.get_window_extent(renderer)
                assert box.width<=bounds.width-2,(sheet_data['name'],text.get_text(),'width')
                assert box.height<=bounds.height-2,(sheet_data['name'],text.get_text(),'height')
            for fmt in ['pdf','svg','png']:fig.savefig(out/(sheet_data['name']+'.'+fmt),dpi=600,facecolor='white')
            combined.savefig(fig,facecolor='white');plt.close(fig)
            caption.append(sheet_data['name']+': '+sheet_data['title']+'. Saved accepted Tasks 1-3; empirical full-population linear quantiles. No simulation, fitting, or refinement rerun. Principal timing units UI. Pairwise signs are row minus column; centers remain independent. Descriptive diagnostics, no compliance or BER claim.')
            layout_checks.append(sheet_data['name'])
    for path,digest in protected.items():assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,path
    (out/'displayed_values.json').write_text(json.dumps(dict(cells=cells,sheets=sheets),indent=2,allow_nan=False))
    (out/'source_metadata.json').write_text(json.dumps(dict(source_directory=str(run),source_results=data,source_sha256={str(p.relative_to(run)):h for p,h in protected.items()}),indent=2,allow_nan=False))
    (out/'captions.txt').write_text('\n\n'.join(caption))
    report=dict(source_files_unchanged=len(protected),sheet_count=len(sheets),verified_display_cells=len(cells),waveform_and_task_signatures_match=True,tail_probabilities_match=True,geometry_identities_verified=True,pairwise_antisymmetry_verified=True,refinement_phase_roles_verified=True,table_text_fits_cells=layout_checks,simulation_performed=False)
    (out/'verification.json').write_text(json.dumps(report,indent=2))
    (out/'verification_summary.md').write_text('Output matrix presentation verification\n\n'+json.dumps(report,indent=2)+'\n\nDisplay precision: six decimals for amplitudes and UI (nine for evaluated/candidate phases), four for Q/SNR/VEC and ps, two for expected counts, three significant decimals in scientific notation for changes and residuals. Source checks use full precision (absolute tolerance 2e-13). Null initial changes have no previous evaluation; no missing optical value is replaced by zero. Source JSON and field paths accompany every displayed data cell.\n\nReproduce:\n\n    .\\.venv\\Scripts\\python.exe scripts/draw_output_matrices.py --run-dir runs/claim16_vec_v2/separated --output-dir drawings/output_matrices_vec_v2\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
