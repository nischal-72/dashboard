from dataclasses import dataclass, field
from typing import List, Tuple

@dataclass
class ProcessSnapshot:
    pid: int
    comm: str
    state: str
    
    # Telemetry
    cpu_pct: float = 0.0
    cpu_time_user: float = 0.0
    cpu_time_system: float = 0.0
    rq_wait_ms: float = 0.0
    io_read_bytes: int = 0
    io_write_bytes: int = 0
    nice: int = 0
    prio: int = 20
    
    # AMMWCS State
    burst_ema: float = 0.0
    io_wait_recent: float = 0.0
    last_run_timestamp: float = 0.0
    
    # AMMWCS Scores
    score: float = 0.0
    reason: str = ""
    metric_f: float = 0.0
    metric_s: float = 0.0
    metric_i: float = 0.0
    metric_p: float = 0.0
    metric_a: float = 0.0
    
    # Baseline Comparison
    baseline_score: float = 0.0
    baseline_rank: int = 0
    baseline_reason: str = ""

@dataclass
class SystemSnapshot:
    timestamp: float
    cpu_util_pct: float
    per_core_util: List[float]
    load_avg: Tuple[float, float, float]
    runnable_tasks: int
    total_tasks: int
    ctx_switch_rate: float
