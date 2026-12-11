"""Compatible scalar B-minus-A comparisons and provenance-preserving exports."""
import csv
from datetime import datetime, timezone
from pathlib import Path
import json
import subprocess
from importlib.metadata import version
from .channel_analysis import metadata
from .validation_workbook import RunTable, write_workbook

UNITS = {'V':('amplitude_voltage',1.), 'mV':('amplitude_voltage',1e-3),
         'uV':('amplitude_voltage',1e-6), 'µV':('amplitude_voltage',1e-6),
         'W':('amplitude_power',1.), 'mW':('amplitude_power',1e-3),
         'uW':('amplitude_power',1e-6), 'nW':('amplitude_power',1e-9),
         'A':('amplitude_current',1.), 'mA':('amplitude_current',1e-3),
         's':('time',1.), 'ps':('time',1e-12), 'ns':('time',1e-9), 'UI':('own_UI',1.)}
POSITION_METRICS = {'shared_phase','independent_center','timing_skew_from_shared'}


def comparison_rows(session):
    results = {k:session.current(k) for k in ('A','B')}
    lookup = {k:{(r['eye_id'],r['metric'],r['method'],UNITS.get(r['unit'],(r['unit'],1))[0]):r
                 for r in (results[k] or {}).get('metrics',[])} for k in results}
    keys = sorted(set(lookup['A']) | set(lookup['B']))
    rows = []
    for key in keys:
        a,b = lookup['A'].get(key),lookup['B'].get(key)
        template = a or b
        unit = template['unit']
        row = dict(eye_id=key[0], metric=key[1], method=key[2], unit=unit,
                   A_value=a['value'] if a else None,A_unit=a['unit'] if a else None,
                   A_status=a['status'] if a else 'unavailable',
                   A_reason=a['reason'] if a else session.status['A'],
                   B_value=b['value'] if b else None,B_unit=b['unit'] if b else None,
                   B_status=b['status'] if b else 'unavailable',
                   B_reason=b['reason'] if b else session.status['B'],difference_B_minus_A=None,
                   difference_reason='',normalization='Each channel uses its own symbol period' if unit=='UI' else '')
        if not a or not b or a['status']!='valid' or b['status']!='valid':
            row['difference_reason'] = 'One or both measurements unavailable or stale'
            if (not a or not b) and all(results.values()):
                missing='A' if not a else 'B'
                if any(k[:3]==key[:3] for k in lookup[missing]):
                    row['difference_reason']='Incompatible physical units; no subtraction'
        elif results['A']['metadata']['pam_order'] != results['B']['metadata']['pam_order']:
            row['difference_reason'] = 'Different PAM orders: eye correspondence is not inferred'
        elif key[1] in POSITION_METRICS:
            row['difference_reason'] = 'No inter-channel delay/skew estimate; nominal references are channel-local'
        else:
            # Different fitting/slicing/support definitions are intentionally not treated as equivalent.
            sa,sb = results['A']['settings'],results['B']['settings']
            ignored={'levels','method'}
            if key[2]=='empirical':
                ignored.update(('amplitude_components','left_components','right_components','amplitude_variance_floor',
                                'timing_variance_floor_ui2','fit_seed','fit_iterations','fit_tolerance'))
            comparable = {k:v for k,v in sa.items() if k not in ignored}
            other = {k:v for k,v in sb.items() if k not in ignored}
            if key[2]=='fitted':
                for values,result in ((comparable,results['A']),(other,results['B'])):
                    scale=UNITS.get(result['metadata']['amplitude_unit'],('',1.))[1]
                    values['amplitude_variance_floor']*=scale**2
            if comparable != other:
                row['difference_reason'] = 'Analysis settings differ (tails, slicing, fitting or eligibility)'
            else:
                # Dimensional variance floors must be compatible after amplitude conversion.
                factor_a=UNITS.get(a['unit'],(a['unit'],1.))[1]
                factor_b=UNITS.get(b['unit'],(b['unit'],1.))[1]
                row['difference_B_minus_A'] = b['value']*factor_b/factor_a-a['value']
                row['difference_reason'] = 'Compatible scalar performance difference B - A; not inter-channel delay'
        rows.append(row)
    return rows


def export_comparison(session, output_root):
    # Same timestamped-run convention, with exclusive creation; never overwrite a reference.
    root = Path(output_root).resolve()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
    output = root/('channel_comparison_'+stamp)
    output.mkdir(parents=True,exist_ok=False)
    rows = comparison_rows(session)
    channels = {}
    for key in ('A','B'):
        capture = session.store.channels[key]
        channels[key] = dict(status=session.status[key], capture=metadata(capture) if capture else None,
                             settings=session.settings[key].__dict__,result=session.current(key))
    try:
        commit = subprocess.check_output(['git','rev-parse','HEAD'], cwd=Path(__file__).resolve().parents[2],
                                         text=True,stderr=subprocess.DEVNULL).strip()
        dirty = bool(subprocess.check_output(['git','status','--porcelain'],cwd=Path(__file__).resolve().parents[2],text=True))
    except (OSError,subprocess.SubprocessError):
        commit,dirty = None,None
    document = dict(schema='two_channel_comparison_v1',relationship=session.store.relationship,
                    difference_definition='Channel B minus Channel A; no automatic alignment or delay inference',
                    software_version=version('dual-tail-characterization'), commit=commit,working_tree_dirty=dirty,
                    comparison=rows,channels=channels)
    (output/'comparison.json').write_text(json.dumps(document,indent=2,allow_nan=False),encoding='utf-8')
    def write_csv(name, records):
        columns=list(dict.fromkeys(k for r in records for k in r)) or ['status','reason']
        with (output/name).open('w',newline='',encoding='utf-8-sig') as stream:
            writer=csv.DictWriter(stream,fieldnames=columns)
            writer.writeheader()
            writer.writerows(records)
    write_csv('comparison.csv',rows)
    tables=[RunTable.from_records('comparison.csv','Channel_Comparison',rows)] if rows else []
    for key in ('A','B'):
        result=channels[key]['result']
        metrics=(result or {}).get('metrics',[])
        write_csv(f'channel_{key}_metrics.csv',metrics)
        tables.append(RunTable.from_records(f'channel_{key}_status.csv',f'{key}_Status',[
            dict(status=channels[key]['status'],metadata=channels[key]['capture'],settings=session.settings[key].__dict__)]))
        if metrics:
            tables.append(RunTable.from_records(f'channel_{key}_metrics.csv',f'{key}_Metrics',metrics))
        if result and result.get('amplitude'):
            for kind, records in [('EH',result['amplitude']['rows']),('Fits',result['amplitude']['components']),
                                   ('Population',result['amplitude']['populations']),('Levels',result['level_statistics'])]:
                tables.append(RunTable.from_records(f'{key}_{kind}.csv',f'{key}_{kind}',records))
            for index,width in enumerate(result['widths']):
                # All event populations/diagnostics retained in JSON; consolidated rows in workbook.
                tables.append(RunTable.from_records(f'{key}_EW_{index}.csv',f'{key}_EW_{index}',width['rows']))
    write_workbook(tables,output,filename='channel_comparison.xlsx')
    return output
