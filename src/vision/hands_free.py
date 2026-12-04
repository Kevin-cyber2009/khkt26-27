"""Dwell timing for accessible hand-pointer selection."""
from __future__ import annotations
import time


class DwellSelector:
    """Activate a target only after a pointer remains on it for dwell_sec."""
    def __init__(self,dwell_sec:float=1.2)->None:
        self.dwell_sec=max(0.,float(dwell_sec));self.item=None;self.since=0.0

    def update(self,item:str|None,now:float|None=None)->str|None:
        t=time.monotonic() if now is None else float(now)
        if item!=self.item:self.item,self.since=item,t;return None
        return item if item is not None and t-self.since>=self.dwell_sec else None
