"""Pattern audit tables built from the retained sequence, never from guards."""
import numpy as np
from .eyes import extract_eye


def pattern_tables(snapshot,waveform,arrays,result=None):
    from .experiment_backend import TableData
    raw=snapshot.to_dict();c=snapshot.config
    if waveform is None:
        return (TableData.records('pattern_metadata.csv','Pattern_Metadata',[
            dict(name='unavailable',status='independent finite lanes do not represent an ordered symbol pattern or history',requested_pattern=raw.get('pattern'))],kind='source model limitation'),)
    symbols=waveform.symbol_indices
    n=len(c.levels);matrix=np.zeros((n,n),dtype=np.int64)
    np.add.at(matrix,(symbols[:-1],symbols[1:]),1)
    metadata=dict(result.metadata) if result else dict(name=c.symbol_mode,profile='Legacy source configuration; no periodicity asserted',source='Existing generator',preview_symbols=' '.join(map(str,symbols[:64])),requested_symbols=len(symbols),period_symbols=None,capture_kind='nonperiodic_capture')
    one,two=len(extract_eye(waveform,1).traces),len(extract_eye(waveform,2).traces)
    metadata.update(retained_transition_count=len(symbols)-1,observed_lanes=int(np.count_nonzero(matrix)),unobserved_lanes=int(np.count_nonzero(matrix==0)),available_1ui_traces=one,available_2ui_traces=two,
        count_scope='retained symbols and adjacent pairs only; no guards or final-to-first join',offset_unit='symbols; separate from eye display offset in UI')
    counts=np.bincount(symbols,minlength=n)
    flat=[dict(start=a,end=b,count=int(matrix[a,b]),status='observed' if matrix[a,b] else 'unobserved') for a in range(n) for b in range(n)]
    return (
        TableData.records('pattern_metadata.csv','Pattern_Metadata',[metadata],kind='pattern source and capture provenance'),
        TableData.records('pattern_symbols.csv','Pattern_Symbols',[dict(symbol_position=i,source_position=metadata.get('offset_symbols',0)+i,level_id=int(symbol),amplitude=c.levels[symbol]) for i,symbol in enumerate(symbols)],units={'amplitude':c.amplitude_unit},kind='retained ordered symbols; no guards'),
        TableData.records('pattern_level_counts.csv','Pattern_Level_Counts',[dict(level_id=i,amplitude=c.levels[i],count=int(counts[i])) for i in range(n)],units={'amplitude':c.amplitude_unit},kind='retained counts'),
        TableData.records('pattern_transition_counts.csv','Pattern_Transition_Counts',flat,kind='retained adjacent-pair counts'),
        TableData.records('pattern_transition_matrix.csv','Pattern_Transition_Matrix',[dict(start=a,**{f'end_{b}':int(matrix[a,b]) for b in range(n)}) for a in range(n)],kind='n by n retained transition matrix'),
    )
