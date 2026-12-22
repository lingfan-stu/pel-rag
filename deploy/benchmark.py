"""Run in a fresh process to measure cold query startup and peak resident memory."""
import ctypes
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
started=time.perf_counter()
import queries
rows=queries.get_leaderboard('2026PEL_S1','avg_hurt_to_people','lk',1)
sql_finished=time.perf_counter()
from rag_store import retrieve
evidence=retrieve('2026春季赛常规赛前几名直接进入总决赛',['2026PEL_S1'],kinds=['rules'])
finished=time.perf_counter()
if os.name=='nt':
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(key,ctypes.c_size_t) for key in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage']]
    counters=Counters()
    counters.cb=ctypes.sizeof(counters)
    ok=ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(-1),ctypes.byref(counters),counters.cb)
    peak=counters.PeakWorkingSetSize/(1024*1024) if ok else None
else:
    import resource
    peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
print(json.dumps(dict(sql_startup_seconds=round(sql_finished-started,3),rag_cold_seconds=round(finished-sql_finished,3),total_seconds=round(finished-started,3),peak_resident_mb=round(peak,1) if peak else None,sql_rows=len(rows),evidence_chunks=len(evidence),platform=sys.platform)))
assert rows and evidence
