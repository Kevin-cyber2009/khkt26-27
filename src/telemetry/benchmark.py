"""CSV/JSON benchmark logger, including headless synthetic benchmark mode."""
from __future__ import annotations
import csv, datetime as dt, json, os, time
from typing import Any

class BenchmarkLogger:
    FIELDS=("timestamp","fps","frame_ms","action_latency_ms","cpu_percent","ram_mb","mode")
    def __init__(self,log_dir:str="logs")->None:
        os.makedirs(log_dir,exist_ok=True); stamp=dt.datetime.now().strftime("%Y%m%d_%H%M%S"); self.csv_path=os.path.join(log_dir,f"benchmark_{stamp}.csv"); self.json_path=os.path.join(log_dir,f"benchmark_{stamp}.json"); self.rows:list[dict[str,Any]]=[]
        with open(self.csv_path,"w",newline="",encoding="utf-8") as f: csv.DictWriter(f,fieldnames=self.FIELDS).writeheader()
        try: import psutil; self._process=psutil.Process(); psutil.cpu_percent(None); self.status="CPU/RAM có psutil"
        except Exception:self._process=None; self.status="psutil thiếu — CPU/RAM để trống"

    def record(self,frame_ms:float,action_latency_ms:float|None=None,mode:str="normal")->dict[str,Any]:
        cpu=ram=""
        if self._process:
            try:cpu=self._process.cpu_percent(None);ram=self._process.memory_info().rss/(1024*1024)
            except Exception:pass
        row={"timestamp":dt.datetime.now().isoformat(timespec="milliseconds"),"fps":1000/max(frame_ms,1e-6),"frame_ms":frame_ms,"action_latency_ms":"" if action_latency_ms is None else action_latency_ms,"cpu_percent":cpu,"ram_mb":ram,"mode":mode}
        self.rows.append(row)
        with open(self.csv_path,"a",newline="",encoding="utf-8") as f:csv.DictWriter(f,fieldnames=self.FIELDS).writerow(row)
        return row

    def close(self)->None:
        with open(self.json_path,"w",encoding="utf-8") as f:json.dump(self.rows,f,ensure_ascii=False,indent=2)

    def synthetic_benchmark(self,frames:int=300)->dict[str,float]:
        """Run deterministic local pipeline timing without camera or microphone."""
        from src.vision.filters import EMAFilter
        filt=EMAFilter(); times=[]
        for i in range(frames):
            start=time.perf_counter();filt(float(i%100));ms=(time.perf_counter()-start)*1000;times.append(ms);self.record(ms,mode="synthetic")
        self.close();return {"frames":float(frames),"mean_frame_ms":sum(times)/len(times),"mean_fps":1000/(sum(times)/len(times))}
