"""Qt-owned scheduling. Worker threads never touch widgets or persist raw media URLs."""
from dataclasses import dataclass,field
from collections import OrderedDict
from pathlib import Path
from typing import Any,Callable
import time, threading, traceback, os, queue
from PySide6.QtCore import QObject,QTimer,Signal
from .core import DATA, Job, Cancelled, save_json, read_json, scrub
from .discovery import http_error

ACTIVE={'等待中','运行中','已暂停','正在停止','正在取消'}
@dataclass(eq=False)
class Task:
    title:str
    group:str
    fn:Any
    done:Any=None
    failed:Any=None
    state:str='等待中'
    percent:float=0
    status:str=''
    job:Job=field(default_factory=Job)
    result:Any=None
    path:str=''
    created:float=field(default_factory=time.time)
    can_pause:bool=False
    record:bool=False
    generation:int=0
    lane:str='local'
    @property
    def active(self):return self.state in ACTIVE

class TaskQueue(QObject):
    changed=Signal(object)
    added=Signal(object)
    removed=Signal(object)
    counts=Signal(int,int)
    finished=Signal(object)
    def __init__(self,cfg,parent=None):
        super().__init__(parent)
        self.cfg=cfg;self.items=[];self.running=set();self.closed=False
        self.pending={lane:OrderedDict() for lane in ('download','inspect','local','voice')}
        self.failed_tasks=set()
        self.signals=queue.Queue()
        self.history_file=DATA/'history.json'
        self.history_dirty=False
        self.pump=QTimer(self);self.pump.setInterval(75);self.pump.timeout.connect(self.tick);self.pump.start()
        self.save_timer=QTimer(self);self.save_timer.setInterval(2000);self.save_timer.timeout.connect(self.flush);self.save_timer.start()
    def load(self):
        rows=read_json(self.history_file,[])
        if not isinstance(rows,list):return
        for row in rows[:200][::-1]:
            if not isinstance(row,dict) or not isinstance(row.get('path'),str):continue
            try:
                t=Task(str(row['title']),str(row.get('group','下载')),None,state='已完成',percent=100,
                       status='已保存',path=row['path'],created=float(row['created']))
                self.items.insert(0,t);self.added.emit(t)
            except (ValueError,TypeError,KeyError):continue
        self._counts()
    def flush(self):
        if not self.history_dirty:return
        try:
            save_json(self.history_file,[dict(title=t.title,group=t.group,path=t.path,created=t.created) for t in self.items if t.path and t.state=='已完成'][:200])
            self.history_dirty=False
        except OSError:pass
    def add(self,title,group,fn,done=None,failed=None,lane='local',pause=False,record=False):
        task=Task(title,group,fn,done,failed,lane=lane,can_pause=pause,record=record)
        self.items.insert(0,task);self.pending[lane][task]=None;self.added.emit(task)
        self._counts();self._start()
        return task
    def _counts(self):
        self.counts.emit(len(self.running)+sum(map(len,self.pending.values())),len(self.failed_tasks))
    def _start(self):
        if self.closed:return
        limits={'download':self.cfg.jobs,'inspect':3,'local':2,'voice':1}
        for task in self.running:limits[task.lane]-=1
        for lane,waiting in self.pending.items():
            for _ in range(min(limits[lane],len(waiting))):
                t,_value=waiting.popitem(last=False)
                t.generation+=1
                gen=t.generation
                t.job=Job(lambda p,m,task=t,g=gen:self.signals.put(('progress',task,g,p,m)))
                t.job.is_live=t.record
                t.state='运行中';t.status='正在准备';t.percent=-1
                self.running.add(t)
                self.changed.emit(t)
                threading.Thread(target=self._work,args=(t,gen),daemon=True,name='flowfetch-'+lane).start()
    def _work(self,t,gen):
        try:
            result=t.fn(t.job)
            t.job.check()
            self.signals.put(('success',t,gen,result,None))
        except Cancelled:self.signals.put(('cancel',t,gen,None,None))
        except Exception as e:
            try:s=http_error(e)
            except Exception:s='操作未完成，请检查输入文件或网络'
            self.signals.put(('cancel' if t.job.cancelled.is_set() else 'fail',t,gen,s,None))
    def tick(self):
        end=time.monotonic()+.025
        while not self.signals.empty() and time.monotonic()<end:
            try:action,t,g,v,m=self.signals.get_nowait()
            except queue.Empty:break
            if t.generation!=g or t not in self.running: continue
            if action=='progress':
                if t.state=='运行中':
                    t.percent=v;t.status=m;self.changed.emit(t)
                continue
            self.running.discard(t)
            callback=None
            if action=='success':
                t.state='已完成';t.percent=100;t.status='已完成'
                if isinstance(v,Path):
                    t.path=str(v);t.status=v.name
                    self.history_dirty=True
                elif t.group=='转写' and hasattr(v,'rows'):
                    t.status=f'共 {len(v.rows)} 段'
                    if v.path:t.path=str(v.path);self.history_dirty=True
                elif isinstance(v,list): t.status=f'共 {len(v)} 项'
                t.result=v
                callback=t.done
            elif action=='cancel':
                t.state='已取消';t.status='任务已取消'
                callback=t.failed;v='已取消'
            else:
                t.state='失败';t.status=v;callback=t.failed
                self.failed_tasks.add(t)
            self.changed.emit(t);self._counts()
            if callback:
                try:callback(v)
                except Exception:
                    import sys
                    sys.excepthook(*sys.exc_info())
            if t.state=='已完成':
                # Results remain accessible. Completed callbacks no longer retain temporary URLs or private paths.
                t.fn=t.done=t.failed=None
            if t.group=='预览':
                t.result=t.fn=t.done=t.failed=None
            self.finished.emit(t)
        self._start()
    def pause(self,t):
        if not t.can_pause:return
        if t.state=='运行中':
            t.job.paused.set();t.state='已暂停';t.status='已暂停，可继续'
        elif t.state=='已暂停':
            t.job.paused.clear();t.state='运行中';t.status='正在继续'
        self.changed.emit(t)
    def cancel(self,t):
        if t in self.running:
            t.job.cancel();t.state='正在取消'
        elif t.state=='等待中':
            self.pending[t.lane].pop(t,None)
            t.state='已取消';t.status='任务已取消'
            if t.failed:t.failed('已取消')
        self.changed.emit(t);self._counts()
    def stop_recording(self,t):
        if t in self.running and t.job.is_live:
            t.job.finish();t.state='正在停止';t.status='整理已录制的片段'
            self.changed.emit(t)
    def retry(self,t):
        if not t.fn or t.active or t.state=='已完成':return
        t.state='等待中';t.result=None;t.percent=0;t.status='';t.path=''
        self.failed_tasks.discard(t);self.pending[t.lane][t]=None
        self.changed.emit(t);self._counts();self._start()
    def remove(self,t):
        if t.active or t not in self.items:return
        self.items.remove(t);self.history_dirty=True;self.failed_tasks.discard(t)
        self.removed.emit(t);self._counts()
    def clear(self,states):
        removed=[t for t in self.items if not t.active and t.state in states]
        if removed:
            pending=set(removed)
            self.items[:]=[t for t in self.items if t not in pending]
            self.failed_tasks.difference_update(pending)
            self.history_dirty=True
            for t in removed:self.removed.emit(t)
            self._counts()
        self.flush()
    def shutdown(self):
        self.closed=True
        for t in list(self.running):t.job.cancel()
        self.flush()
