"""Versioned VEC correction from accepted saved moments/EH; no waveform or fitting."""
import argparse
import copy
import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from dual_tail_characterization.vec import tail_based_vec,vec_metadata,vec_signature,VEC_FORMULA_VERSION
from dual_tail_characterization.amplitude_metrics import amplitude_tables,DEFINITIONS
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=Path('drawings/dual_tail_overlay'))
    parser.add_argument('--output-dir',type=Path,default=Path('runs/claim16_vec_v2/separated'))
    args=parser.parse_args();source=args.run_dir.resolve();out=args.output_dir.resolve()
    if out==source or source in out.parents:parser.error('Use a separate versioned output directory')
    protected={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('*') if p.is_file()}
    original=json.loads((source/'amplitude_analysis.json').read_text());result=copy.deepcopy(original)
    declaration=dict(amplitude_quantity='electrical_voltage',common_impedance_reference='Common fixed impedance reference declared for the existing electrical voltage validation dataset',unit=original['metadata']['amplitude_unit'])
    if declaration['unit']!='V':parser.error('This correction command explicitly declares the accepted voltage validation dataset; other quantities require a separate declaration')
    convention=vec_metadata(**declaration)
    signature=vec_signature(original['source_signature'],original['task1_signature'],convention)
    result['metadata'].update(convention,metric_source_signature=signature,definitions=DEFINITIONS,
        historical_amplitude_sha256=hashlib.sha256((source/'amplitude_analysis.json').read_bytes()).hexdigest(),
        metadata_origin='Explicit user-authorized voltage validation declaration; original input metadata preserved',
        waveform_signature_note='source_signature remains the unchanged waveform fingerprint; metric_source_signature identifies the revised calculation and declaration')
    comparisons=[]
    expected=[2.7036748606258083,3.504223200674047,2.662901260722394]
    import math
    for old,row in zip(original['eyes'],result['eyes']):
        correction=tail_based_vec(row['mean_spacing'],row['EH'],tail_support=row['EH_tail_support_status'],**declaration)
        row.update(correction,metric_source_signature=signature)
        for key,value in old.items():
            if key not in ('tail_based_VEC_dB','VEC_status'):assert row[key]==value,key
        assert math.isclose(row['tail_based_VEC_dB'],expected[row['eye_id']],rel_tol=0,abs_tol=1e-12)
        comparisons.append(dict(eye_id=row['eye_id'],mean_spacing=row['mean_spacing'],EH=row['EH'],historical_VEC_dB=old['tail_based_VEC_dB'],corrected_VEC_dB=row['tail_based_VEC_dB'],vec_log_factor=row['vec_log_factor'],vec_convention=row['vec_convention'],vec_formula_version=VEC_FORMULA_VERSION,VEC_status=row['VEC_status']))
    result['signal'].update(convention,metric_source_signature=signature)
    assert result['levels']==original['levels']
    out.mkdir(parents=True,exist_ok=True)
    for name in ['shared_phase_analysis.json','eye_timing_analysis.json','config.json','gui_config.json','measurement_settings.json','dual_tail_vertices.json','dual_tail_display_projection.json','waveform.npz']:
        if (source/name).exists():shutil.copy2(source/name,out/name)
    (out/'amplitude_analysis.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    (out/'vec_quantity_declaration.json').write_text(json.dumps(dict(declaration,metadata_origin=result['metadata']['metadata_origin'],metric_source_signature=signature),indent=2),encoding='utf-8')
    (out/'vec_correction_comparison.json').write_text(json.dumps(comparisons,indent=2),encoding='utf-8')
    tables=[t.export_table() for t in amplitude_tables(SimpleNamespace(**result))]
    sp=json.loads((source/'shared_phase_analysis.json').read_text());timing=json.loads((source/'eye_timing_analysis.json').read_text())
    for file,sheet,rows in [('shared_phase_iterations.csv','Shared_Phase_Iterations',sp['iterations']),('shared_phase_eyes.csv','Shared_Phase_Eyes',sp['eyes']),('eye_timing_geometry.csv','Eye_Timing_Geometry',timing['rows']),('eye_timing_skew.csv','Eye_Timing_Skew',timing['skew'])]:
        tables.append(RunTable.from_records(file,sheet,rows))
    tables.append(RunTable.from_records('vec_provenance.csv','VEC_Provenance',[dict(result['metadata'])]))
    for table in tables:table.write_csv(out)
    write_workbook(tables,out)
    # A separate optical formula example, explicitly illustrative, never a relabeled waveform.
    optical=tail_based_vec(2,1,unit='mW',amplitude_quantity='linear_optical_power',calibration=dict(quantity='linear_optical_power',calibrated=True,provenance='Illustrative supplied calibration for formula verification; no acquired optical data'))
    (out/'illustrative_optical_formula.json').write_text(json.dumps(dict(example_kind='illustrative analytic example; not calibrated acquired data',D=2,EH=1,**optical),indent=2),encoding='utf-8')
    for path,digest in protected.items():assert hashlib.sha256(path.read_bytes()).hexdigest()==digest,path
    verification=dict(historical_files_unchanged=len(protected),levels_unchanged=True,EH_EW_phase_centers_Q_SNR_counts_unchanged=True,waveform_copied_without_generation=True,metric_source_signature=signature,vec_formula_version=VEC_FORMULA_VERSION,comparison=comparisons)
    (out/'verification.json').write_text(json.dumps(verification,indent=2),encoding='utf-8')
    (out/'report.md').write_text('# Claim 16 VEC correction\n\nElectrical voltage validation data remains voltage. The authorized common-impedance convention uses 20 log10(D/EH). Corrected VEC (dB): '+', '.join(f"Eye {r['eye_id']}: {r['corrected_VEC_dB']:.4f}" for r in comparisons)+'.\n\nSource: '+str(source)+'. Historical results remain unchanged. The original waveform and Task 1/2 signatures are preserved because their numerical sources are unchanged. The revised metric_source_signature records the changed formula version and explicit quantity declaration. Input snapshots remain historical; vec_quantity_declaration.json is the separately recorded declaration.\n\nAll EH/EW, shared phase, independent centers, Q, pair SNR, population counts and level statistics are unchanged. JSON/CSV/XLSX use the shared VEC calculation and export the convention, log factor, formula version and individual status. The optical formula example is illustrative, not acquired optical data.\n\nNo generation, crossing extraction, refinement or estimator fitting was run by this correction command.\n',encoding='utf-8')
    print(json.dumps(verification,indent=2))


if __name__=='__main__':main()
