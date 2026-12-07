"""Run ownership and worker coordination. No widget calls on worker threads."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
import queue
import uuid
from .experiment_backend import generate_experiment


def now():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    token: str
    snapshot: object
    plot_settings: object
    output_directory: str
    status: str
    created_at: str
    completed_at: str | None = None
    data: object = None
    error: str | None = None
    eh_settings: object = None
    eh_result: object = None
    ew_settings: object = None
    ew_result: object = None
    shared_phase_settings: object = None
    shared_phase_result: object = None
    eye_timing_result: object = None
    amplitude_result: object = None


class RunController:
    def __init__(self):
        self.records={}
        self.selected_id=None
        self.events=queue.Queue()
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="pam-worker")
        self.closed=False
        self.busy=False
        self.active_job=None
        self.active_operation=None
        self.current_snapshot_json=None

    def open_saved(self,directory,*,output_directory=None):
        if self.busy or self.closed:raise RuntimeError('Wait for the current worker before opening a run')
        from .run_io import load_saved_run
        record=load_saved_run(directory,output_directory=output_directory)
        if record.run_id in self.records:raise ValueError('This run ID is already open; remove it before reopening')
        self.records[record.run_id]=record;self.selected_id=record.run_id
        self.mark_inputs(record.snapshot)
        return record

    def mark_inputs(self,snapshot):
        self.current_snapshot_json=snapshot.snapshot_json if snapshot is not None else None

    def is_stale(self,record):
        return self.current_snapshot_json!=record.snapshot.snapshot_json

    def start(self,snapshot,plot_settings,output_root,eh_settings=None):
        if self.busy or self.closed:
            raise RuntimeError("A worker is already active or the application is closed")
        run_id=uuid.uuid4().hex
        output=str(Path(output_root)/f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{run_id[:8]}")
        record=RunRecord(run_id,uuid.uuid4().hex,snapshot,plot_settings,output,"running",now(),eh_settings=eh_settings)
        self.records[run_id]=record
        self.selected_id=run_id
        self.mark_inputs(snapshot)
        self.busy=True
        self.active_job=(run_id,record.token)
        self.active_operation="generation"
        def worker():
            try:
                result=generate_experiment(snapshot,lambda message:self.events.put((run_id,record.token,"log",message)))
                self.events.put((run_id,record.token,"generated",result))
                if eh_settings is not None:
                    from .eye_height import analyze_run
                    self.events.put((run_id,record.token,'log','Computing prescribed / empirical / fitted EH for the new run'))
                    try:self.events.put((run_id,record.token,'eye_height',analyze_run(replace(record,data=result),eh_settings)))
                    except Exception as exc:self.events.put((run_id,record.token,'eye_height_failed',f'{type(exc).__name__}: {exc}'))
            except Exception as exc:
                self.events.put((run_id,record.token,"failed",f"{type(exc).__name__}: {exc}"))
            finally:
                self.events.put((run_id,record.token,"idle",None))
        self.executor.submit(worker)
        return record

    def export_selected(self):
        if self.busy or self.closed:
            raise RuntimeError("A worker is already active or the application is closed")
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:
            raise ValueError("Select a successfully generated run first")
        self.busy=True
        self.active_job=(record.run_id,record.token)
        self.active_operation="export"
        def worker():
            try:
                from .experiment_export import export_run
                export_run(record)
                self.events.put((record.run_id,record.token,"exported",record.output_directory))
            except Exception as exc:
                self.events.put((record.run_id,record.token,"export_failed",f"{type(exc).__name__}: {exc}"))
            finally:
                self.events.put((record.run_id,record.token,"idle",None))
        self.executor.submit(worker)

    def set_eh_settings(self,run_id,settings):
        if self.busy:raise RuntimeError("Wait for the active numerical/export operation")
        record=self.records[run_id]
        if record.eh_settings!=settings:
            self.records[run_id]=replace(record,eh_settings=settings,eh_result=None,ew_result=None)

    def set_ew_settings(self,run_id,settings):
        if self.busy:raise RuntimeError('Wait for the active numerical/export operation')
        record=self.records[run_id]
        if record.ew_settings!=settings:self.records[run_id]=replace(record,ew_settings=settings,ew_result=None)

    def analyze_width_selected(self,settings):
        if self.busy or self.closed:raise RuntimeError('A worker is active or the application is closed')
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:raise ValueError('Select a completed saved run first')
        self.set_ew_settings(record.run_id,settings);record=self.records[record.run_id]
        self.busy=True;self.active_job=(record.run_id,record.token);self.active_operation='eye_width'
        def worker():
            try:
                from .eye_width import analyze_width
                result=analyze_width(record,settings,lambda message:self.events.put((record.run_id,record.token,'log',message)))
                self.events.put((record.run_id,record.token,'eye_width',result))
            except Exception as exc:self.events.put((record.run_id,record.token,'eye_width_failed',f'{type(exc).__name__}: {exc}'))
            finally:self.events.put((record.run_id,record.token,'idle',None))
        self.executor.submit(worker)

    def set_shared_phase_settings(self,run_id,settings):
        if self.busy:raise RuntimeError('Wait for the active numerical/export operation')
        record=self.records[run_id]
        if record.shared_phase_settings!=settings:self.records[run_id]=replace(record,shared_phase_settings=settings,shared_phase_result=None,eye_timing_result=None,amplitude_result=None)

    def refine_shared_phase_selected(self,settings):
        if self.busy or self.closed:raise RuntimeError('A worker is active or the application is closed')
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:raise ValueError('Select a completed saved run first')
        if record.data.waveform is None:raise ValueError('Shared phase needs a saved continuous waveform; independent lanes have no shared clock')
        self.set_shared_phase_settings(record.run_id,settings);record=self.records[record.run_id]
        self.busy=True;self.active_job=(record.run_id,record.token);self.active_operation='shared_phase'
        def worker():
            try:
                from .shared_phase import refine_shared_phase
                result=refine_shared_phase(record,settings,lambda message:self.events.put((record.run_id,record.token,'log',message)))
                self.events.put((record.run_id,record.token,'shared_phase',result))
            except Exception as exc:self.events.put((record.run_id,record.token,'shared_phase_failed',f'{type(exc).__name__}: {exc}'))
            finally:self.events.put((record.run_id,record.token,'idle',None))
        self.executor.submit(worker)

    def compute_eye_timing_selected(self):
        if self.busy or self.closed:raise RuntimeError('A worker is active or application closed')
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:raise ValueError('Select a saved run first')
        from .shared_phase_plotting import current_shared_phase
        sp=current_shared_phase(record)
        if sp is None or sp.status!='converged':raise ValueError('Refine shared phase to convergence first')
        self.records[record.run_id]=replace(record,eye_timing_result=None)
        self.busy=True;self.active_job=(record.run_id,record.token);self.active_operation='eye_timing'
        def worker():
            try:
                from .eye_timing import compute_eye_timing
                result=compute_eye_timing(record,lambda m:self.events.put((record.run_id,record.token,'log',m)))
                self.events.put((record.run_id,record.token,'eye_timing',result))
            except Exception as exc:self.events.put((record.run_id,record.token,'eye_timing_failed',f'{type(exc).__name__}: {exc}'))
            finally:self.events.put((record.run_id,record.token,'idle',None))
        self.executor.submit(worker)

    def compute_amplitude_selected(self):
        if self.busy or self.closed:raise RuntimeError('A worker is active or application closed')
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:raise ValueError('Select a saved run first')
        from .shared_phase_plotting import current_shared_phase
        sp=current_shared_phase(record)
        if sp is None or sp.status!='converged':raise ValueError('Refine shared phase to convergence first')
        self.records[record.run_id]=replace(record,amplitude_result=None)
        self.busy=True;self.active_job=(record.run_id,record.token);self.active_operation='amplitude'
        def worker():
            try:
                from .amplitude_metrics import compute_amplitude_metrics
                result=compute_amplitude_metrics(record,lambda m:self.events.put((record.run_id,record.token,'log',m)))
                self.events.put((record.run_id,record.token,'amplitude',result))
            except Exception as exc:self.events.put((record.run_id,record.token,'amplitude_failed',f'{type(exc).__name__}: {exc}'))
            finally:self.events.put((record.run_id,record.token,'idle',None))
        self.executor.submit(worker)

    def analyze_selected(self,settings):
        if self.busy or self.closed:raise RuntimeError("A worker is already active or the application is closed")
        record=self.records.get(self.selected_id)
        if record is None or record.data is None:raise ValueError("Select a completed run first")
        self.set_eh_settings(record.run_id,settings)
        record=self.records[record.run_id]
        self.busy=True;self.active_job=(record.run_id,record.token);self.active_operation="eye_height"
        def worker():
            try:
                from .eye_height import analyze_run
                self.events.put((record.run_id,record.token,"eye_height",analyze_run(record,settings)))
            except Exception as exc:
                self.events.put((record.run_id,record.token,"eye_height_failed",f"{type(exc).__name__}: {exc}"))
            finally:self.events.put((record.run_id,record.token,"idle",None))
        self.executor.submit(worker)

    def accept(self,event):
        run_id,token,kind,payload=event
        if self.closed:
            return False
        if kind=="idle" and self.active_job==(run_id,token):
            self.busy=False
            self.active_job=None
            self.active_operation=None
        record=self.records.get(run_id)
        if record is None or record.token!=token:
            return False
        if kind=="generated":
            self.records[run_id]=replace(record,data=payload,status="complete",completed_at=now())
        elif kind=="failed":
            self.records[run_id]=replace(record,status="failed",error=payload,completed_at=now())
        elif kind=="exported":
            self.records[run_id]=replace(record,status="exported",error=None)
        elif kind=="export_failed":
            self.records[run_id]=replace(record,error=payload)
        elif kind=="eye_height":
            self.records[run_id]=replace(record,eh_result=payload,eh_settings=payload.settings,ew_result=None,error=None)
        elif kind=='shared_phase':
            if payload.settings==record.shared_phase_settings:self.records[run_id]=replace(record,shared_phase_result=payload,eye_timing_result=None,amplitude_result=None,error=None)
        elif kind=='shared_phase_failed':self.records[run_id]=replace(record,shared_phase_result=None,eye_timing_result=None,amplitude_result=None,error=payload)
        elif kind=='eye_timing':
            from .eye_timing import phase_signature
            if payload.task1_signature==phase_signature(record.shared_phase_result):self.records[run_id]=replace(record,eye_timing_result=payload,error=None)
        elif kind=='amplitude':
            from .eye_timing import phase_signature
            if payload.task1_signature==phase_signature(record.shared_phase_result):self.records[run_id]=replace(record,amplitude_result=payload,error=None)
        elif kind=='amplitude_failed':self.records[run_id]=replace(record,amplitude_result=None,error=payload)
        elif kind=='eye_timing_failed':self.records[run_id]=replace(record,eye_timing_result=None,error=payload)
        elif kind=="eye_height_failed":
            self.records[run_id]=replace(record,eh_result=None,ew_result=None,error=payload)
        elif kind=='eye_width':
            from .eye_width import eh_signature
            if payload.eh_dependency==eh_signature(record.eh_result):self.records[run_id]=replace(record,ew_result=payload,ew_settings=payload.settings,error=None)
            else:self.records[run_id]=replace(record,ew_result=None,error='EW stale: EH dependency changed during calculation')
        elif kind=='eye_width_failed':self.records[run_id]=replace(record,ew_result=None,error=payload)
        return True

    def set_plot(self,run_id,settings):
        record=self.records[run_id]
        self.records[run_id]=replace(record,plot_settings=settings)

    def remove(self,run_id):
        self.records.pop(run_id,None)
        if self.selected_id==run_id:
            self.selected_id=next(reversed(self.records),None)

    def close(self):
        self.closed=True
        self.records.clear()
        self.executor.shutdown(wait=False,cancel_futures=True)
