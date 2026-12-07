"""Ordered symbol sources, independent of amplitudes and waveform shaping.

Conventions and verification references: docs/test_patterns.md.
"""
from dataclasses import dataclass
import hashlib
import json
import numpy as np

IEEE13='https://www.ieee802.org/3/bs/comments/P802d3bs_D1p1_comments_final_Cl.pdf'
IEEE31='https://www.ieee802.org/3/bs/public/16_09/palkert_3bs_01_0916.pdf'
ANRITSU='https://dl.cdn-anritsu.com/en-en/test-measurement/files/Application-Notes/Application-Note/mp1900a-pam-ber-ef1000.pdf'
KEYSIGHT='https://www.keysight.com/us/en/assets/7018-04746/application-notes/5992-0527.pdf'
REF13='1031320220111130103121231210012102121023131112'
REF31='22222222222222012222222222220002222222222201201222'

CATALOG={
 'random':dict(label='Random',description='Independent random symbols with configured level probabilities and simulator seed.',source='Project random-symbol model',profile='IID random',pam4=False),
 'explicit':dict(label='Explicit Sequence',description='Ordered user symbol IDs; finite capture or explicitly repeated sequence.',source='User supplied sequence',profile='User defined',pam4=False),
 'PRBS13Q':dict(label='PRBS13Q',description='8191-symbol Gray-coded PRBS13; published seed and output convention.',source=IEEE13,profile='IEEE P802.3bs D1.1 final comment 72, clause 120.5.10.2.3; 2016-01-12; reference-vector verified',pam4=True),
 'PRBS31Q':dict(label='PRBS31Q',description='2147483647-symbol cycle; streamed capture with logarithmic state advancement.',source=IEEE31,profile='Palkert/Gupta September 2016, comment 552, slides 5-7; inverted PRBS31 then Gray coding; reference-vector verified',pam4=True),
 'SSPRQ':dict(label='SSPRQ (unavailable)',description='Unavailable: historical 32766/65535-symbol profiles differ; final intended sequence and independent reference file have not been verified. Import an explicit sequence instead.',source='https://www.ieee802.org/3/bs/public/adhoc/smf/16_04_19/anslow_01_0416_smf.pdf',profile='Not verified; no substitute generated',pam4=True,available=False),
 'JP03A':dict(label='JP03A',description='Repeating symbol pair [0,3].',source=KEYSIGHT,profile='Keysight 5992-0527, page 7; IEEE 802.3-2014 clause 94.2.9.1',pam4=True),
 'JP03B':dict(label='JP03B',description='[0,3] repeated 15 times, then [3,0] repeated 16 times; period 62 symbols.',source=KEYSIGHT,profile='Keysight 5992-0527, page 7; IEEE 802.3-2014 clause 94.2.9.2; cross-checked Anritsu PAM4 patterns table',pam4=True),
 'linearity':dict(label='Linearity (legacy 160 UI)',description='Legacy profile [0,1,2,3,0,3,0,3,2,1], each level held 16 symbols. Not a claim of the latest linearity-test requirement.',source=ANRITSU,profile='MP1900A High-Speed PAM Signal Generation and BER Measurements, PDF page 14, PAM4 Test Patterns table; legacy transmitter linearity',pam4=True),
 'square':dict(label='Square Wave (8 high / 8 low)',description='Fixed profile: eight symbols at level 3, then eight at level 0.',source=ANRITSU,profile='MP1900A application note, PDF page 14, PAM4 Test Patterns table, Square profile',pam4=True),
 'custom_linearity':dict(label='Custom Linearity',description='Editable level order and integer dwell per level; explicitly custom.',source='User configured; no standard conformance claimed',profile='Custom ordered level dwells',pam4=False),
 'custom_square':dict(label='Custom Square Wave',description='Selected high level then low level, with integer dwell in symbol UI.',source='User configured; no standard conformance claimed',profile='Custom two-level square wave',pam4=False),
}


def integer(value,field,minimum=0):
    if isinstance(value,bool):raise ValueError(f'{field} must be an integer')
    try:
        result=int(value)
        if isinstance(value,str):
            if str(result)!=value.strip().lstrip('+'):
                if float(value)!=result:raise ValueError()
        elif not isinstance(value,(int,np.integer)) and float(value)!=result:raise ValueError()
        if result<minimum:raise ValueError()
    except (ValueError,TypeError,OverflowError):raise ValueError(f'{field} must be an integer >= {minimum}')
    return result


def normalize_pattern(raw,nlevels):
    if not isinstance(raw,dict):raise ValueError('pattern must be an object')
    allowed={'name','offset_symbols','initial_state','repeat','sequence','low_level','high_level','low_dwell_ui','high_dwell_ui','level_order','dwell_ui'}
    if set(raw)-allowed:raise ValueError(f'Unknown pattern fields: {sorted(set(raw)-allowed)}')
    name=raw.get('name','random')
    if name not in CATALOG:raise ValueError('Unknown test pattern')
    entry=CATALOG[name]
    if not entry.get('available',True):raise ValueError(entry['description'])
    if entry['pam4'] and nlevels!=4:raise ValueError(f'{entry["label"]} requires exactly four levels')
    result=dict(name=name,offset_symbols=integer(raw.get('offset_symbols',0),'Pattern start offset [symbols]'))
    if result['offset_symbols']>2**63-1:raise ValueError('Pattern offset must be <= 2**63-1 symbols')
    if name=='random' and result['offset_symbols']:
        raise ValueError('Random pattern supports offset 0 only; its simulator seed defines the capture')
    if name in ('PRBS13Q','PRBS31Q'):
        degree=13 if name=='PRBS13Q' else 31
        seed=raw.get('initial_state') or ('0000010101011' if degree==13 else '1'*31)
        if not isinstance(seed,str) or len(seed)!=degree or set(seed)-{'0','1'} or '1' not in seed:
            raise ValueError(f'{name} initial state must be {degree} bits, nonzero, S0 first')
        result['initial_state']=seed
    if name=='explicit':
        sequence=raw.get('sequence')
        if not isinstance(sequence,(list,tuple)) or not sequence:raise ValueError('Explicit pattern requires a nonempty symbol sequence')
        result['sequence']=[integer(i,'Explicit symbol ID') for i in sequence]
        if any(i>=nlevels for i in result['sequence']):raise ValueError('Explicit pattern symbol ID outside configured alphabet')
        repeat=raw.get('repeat',False)
        if not isinstance(repeat,bool):raise ValueError('Explicit repeat must be true or false')
        result['repeat']=repeat
    if name=='custom_square':
        for key,default in (('low_level',0),('high_level',nlevels-1),('low_dwell_ui',8),('high_dwell_ui',8)):
            result[key]=integer(raw.get(key,default),key,1 if 'dwell' in key else 0)
        if max(result['low_level'],result['high_level'])>=nlevels or result['low_level']==result['high_level']:
            raise ValueError('Square wave needs two different configured level IDs')
    if name=='custom_linearity':
        order=raw.get('level_order',list(range(nlevels)))
        dwell=raw.get('dwell_ui',[16]*len(order)) if isinstance(order,list) else []
        if not isinstance(order,list) or not order or not isinstance(dwell,list) or len(dwell)!=len(order):
            raise ValueError('Custom Linearity needs equal-length nonempty level_order and dwell_ui lists')
        result['level_order']=[integer(i,'Linearity level ID') for i in order]
        result['dwell_ui']=[integer(i,'Linearity dwell [UI]',1) for i in dwell]
        if max(result['level_order'])>=nlevels:raise ValueError('Linearity level outside configured alphabet')
    if name=='custom_square' and result['low_dwell_ui']+result['high_dwell_ui']>2**31-1:
        raise ValueError('Custom square period must be <= 2**31-1 symbols')
    if name=='custom_linearity' and sum(result['dwell_ui'])>2**31-1:
        raise ValueError('Custom linearity period must be <= 2**31-1 symbols')
    return result


@dataclass(frozen=True)
class PatternResult:
    symbols: np.ndarray
    before: np.ndarray
    after: np.ndarray
    metadata: dict


def _step(state,degree,taps):
    feedback=(state & taps).bit_count() & 1
    return ((state<<1)&((1<<degree)-1))|feedback,feedback


def _apply(transform,value):
    result=0
    while value:
        bit=value & -value;result^=transform[bit.bit_length()-1];value^=bit
    return result


def advance_state(state,steps,degree,taps):
    """Jump over GF(2), O(degree**2 log steps); never store a PRBS cycle."""
    transform=[_step(1<<i,degree,taps)[0] for i in range(degree)]
    while steps:
        if steps&1:state=_apply(transform,state)
        transform=[_apply(transform,value) for value in transform]
        steps>>=1
    return state


def _prbs(spec,start,count):
    degree=13 if spec['name']=='PRBS13Q' else 31
    taps=sum(1<<i for i in ((0,1,11,12) if degree==13 else (27,30)))
    state=sum(int(bit)<<i for i,bit in enumerate(spec['initial_state']))
    state=advance_state(state,(2*start)%((1<<degree)-1),degree,taps)
    output=np.empty(count,dtype=np.int64);mapping=(0,1,3,2);invert=int(degree==31)
    for i in range(count):
        state,a=_step(state,degree,taps);state,b=_step(state,degree,taps)
        output[i]=mapping[2*(a^invert)+(b^invert)]
    return output


def generate_symbols(settings,nlevels,count,*,seed=123,probabilities=None,guard_count=1):
    """Return retained indices and genuine source neighbors (not retained-wrap guards)."""
    spec=normalize_pattern(settings,nlevels);count=integer(count,'Requested symbols',1)
    guard_count=integer(guard_count,'Guard symbols');name=spec['name'];offset=spec['offset_symbols']
    entry=CATALOG[name];period=None;rule=''
    if name=='random':
        rng=np.random.default_rng(np.random.SeedSequence(seed).spawn(3)[0])
        retained=rng.choice(nlevels,count,p=probabilities)
        neighbors=rng.choice(nlevels,2*guard_count,p=probabilities)
        before,after=neighbors[:guard_count],neighbors[guard_count:]
        rule='independent random neighbors after retained draws; no periodic wrap'
    else:
        if name.startswith('PRBS'):
            period=2**(13 if name=='PRBS13Q' else 31)-1
            values=_prbs(spec,(offset-guard_count)%period,count+2*guard_count)
        else:
            if name=='JP03A':order,dwell=[0,3],[1,1]
            elif name=='JP03B':order,dwell=[0,3]*15+[3,0]*16,[1]*62
            elif name=='linearity':order,dwell=[0,1,2,3,0,3,0,3,2,1],[16]*10
            elif name=='square':order,dwell=[3,0],[8,8]
            elif name=='custom_square':order,dwell=[spec['high_level'],spec['low_level']],[spec['high_dwell_ui'],spec['low_dwell_ui']]
            elif name=='custom_linearity':order,dwell=spec['level_order'],spec['dwell_ui']
            else:order,dwell=spec['sequence'],[1]*len(spec['sequence'])
            boundaries=np.cumsum(dwell,dtype=np.int64)
            if name!='explicit' or spec['repeat']:period=int(boundaries[-1])
            if period is None and offset+count>len(order):raise ValueError('Finite explicit sequence is shorter than offset + requested symbols; enable repeat or provide more data')
            if period:
                positions=(np.arange(count+2*guard_count,dtype=np.int64)+(offset-guard_count)%period)%period
            else:
                positions=np.clip(np.arange(count+2*guard_count,dtype=np.int64)+offset-guard_count,0,len(order)-1)
            values=np.asarray(order,dtype=np.int64)[np.searchsorted(boundaries,positions,side='right')]
        before=values[:guard_count];retained=values[guard_count:guard_count+count];after=values[guard_count+count:]
        rule='actual periodic neighbors; wrap only at source period boundary' if period else 'actual finite-sequence neighbors; constant extension only beyond supplied record'
    capture=('nonperiodic_capture' if period is None else 'partial_capture' if count<period else 'one_full_period' if count==period else
             'repeated_full_periods' if count%period==0 else 'full_periods_plus_partial')
    metadata=dict(name=name,label=entry['label'],profile=entry['profile'],source=entry['source'],description=entry['description'],
        effective_settings=spec,offset_symbols=offset,requested_symbols=count,period_symbols=period,capture_kind=capture,
        full_periods=count//period if period else None,partial_symbols=count%period if period else None,
        repetition_behavior='periodic source, repeated as needed' if period else 'finite/nonperiodic source',guard_policy=rule,
        simulator_seed=seed,initial_state=spec.get('initial_state'),state_order='S0 first; S0 stored in bit 0',
        polynomial=('1+x+x^2+x^12+x^13' if name=='PRBS13Q' else '1+x^28+x^31') if name.startswith('PRBS') else None,
        feedback_register_indices=([0,1,11,12] if name=='PRBS13Q' else [27,30]) if name.startswith('PRBS') else None,
        output_inversion=(name=='PRBS31Q') if name.startswith('PRBS') else None,
        bit_to_level_mapping={'00':0,'01':1,'10':3,'11':2} if name.startswith('PRBS') else None,
        bit_convention='right shift register S(i+1)=S(i); emit new feedback; PRBS31 feedback output inverted; consecutive first bit MSB, second LSB; map 00/01/10/11 to 0/1/3/2' if name.startswith('PRBS') else None,
        retained_sha256=hashlib.sha256(np.asarray(retained,dtype='<i8').tobytes()).hexdigest(),
        preview_symbols=' '.join(map(str,retained[:64])))
    for array in (retained,before,after):array.flags.writeable=False
    return PatternResult(retained,before,after,metadata)


def with_pattern(configuration,settings):
    """Select a source without editing prescribed amplitudes, contexts or connectors.

    History lane endpoint cells are derived summaries, so refresh those cached
    fields while preserving the actual level/proposal/context input records.
    """
    import copy
    from .experiment_config import ExperimentConfig
    from .lane_parameters import effective_parameters
    raw=configuration.to_dict() if hasattr(configuration,'to_dict') else copy.deepcopy(configuration)
    overrides=raw.pop('lane_overrides',None)
    raw['pattern']=settings
    raw['base'].update(symbol_mode='random',sequence=None)
    base=ExperimentConfig.parse(raw)
    if overrides:
        lookup={(r['start'],r['end']):r for r in effective_parameters(base)}
        if base.mode in ('shared_endpoints','history_endpoints'):
            for row in overrides:
                for key in ('mean_start','mean_end','sigma_start','sigma_end','weight'):
                    row[key]=lookup[row['start'],row['end']][key]
        raw=base.to_dict();raw['lane_overrides']=overrides
        return ExperimentConfig.parse(raw)
    return base
