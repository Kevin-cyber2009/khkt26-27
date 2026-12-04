"""Local trial-by-trial evaluation log and accuracy summaries."""
from __future__ import annotations
import csv, datetime as dt, json, os
from collections import defaultdict
from typing import Any

class EvaluationLogger:
    """Save expected/predicted labels and export accuracy by expected label."""
    FIELDS=("timestamp","scenario","expected","predicted","correct","latency_ms","notes")
    def __init__(self,log_dir:str="logs")->None:
        os.makedirs(log_dir,exist_ok=True);stamp=dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.csv_path=os.path.join(log_dir,f"eval_{stamp}.csv");self.json_path=os.path.join(log_dir,f"eval_{stamp}.json");self.rows:list[dict[str,Any]]=[]
        with open(self.csv_path,"w",newline="",encoding="utf-8") as f:csv.DictWriter(f,fieldnames=self.FIELDS).writeheader()

    def record(self,scenario:str,expected:str,predicted:str,latency_ms:float|None=None,notes:str="")->dict[str,Any]:
        row={"timestamp":dt.datetime.now().isoformat(timespec="milliseconds"),"scenario":scenario,"expected":expected,"predicted":predicted,"correct":bool(expected==predicted),"latency_ms":"" if latency_ms is None else float(latency_ms),"notes":notes}
        self.rows.append(row)
        with open(self.csv_path,"a",newline="",encoding="utf-8") as f:csv.DictWriter(f,fieldnames=self.FIELDS).writerow(row)
        self.close();return row

    def summary(self)->dict[str,dict[str,float|int]]:
        counts:dict[str,list[int]]=defaultdict(lambda:[0,0])
        for row in self.rows:
            counts[str(row["expected"])][0]+=int(bool(row["correct"]));counts[str(row["expected"])][1]+=1
        return {label:{"correct":hit,"total":total,"accuracy_pct":100*hit/total if total else 0.0} for label,(hit,total) in counts.items()}

    def close(self)->None:
        with open(self.json_path,"w",encoding="utf-8") as f:json.dump({"trials":self.rows,"summary_by_expected":self.summary()},f,ensure_ascii=False,indent=2)

class GestureActionRouter:
    """Dispatch a stable gesture once per pose, with a global cooldown."""
    def __init__(self,mapping:dict[str,str]|None=None,cooldown_sec:float=1.0)->None:
        self.mapping=mapping or {};self.cooldown_sec=cooldown_sec;self.last_fire=-1e9;self.latched=None
    def dispatch(self,gesture:str|None,handler:Any,now:float)->str|None:
        if gesture is None:self.latched=None;return None
        action=self.mapping.get(gesture)
        # Releasing a held mouse button and unlocking are safety actions; never delay them.
        cooldown_exempt=action in {"mouse_up","pause_toggle","toggle_pause"}
        if not action or gesture==self.latched or (now-self.last_fire<self.cooldown_sec and not cooldown_exempt):return None
        handler(action);self.latched=gesture;self.last_fire=now;return action
