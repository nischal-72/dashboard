
import math

FAIRNESS_WINDOW_SEC = 0.3
AGING_WINDOW_SEC = 1.0
EMA_ALPHA = 0.4
EPSILON = 1e-6
MAX_PRIORITY = 40

def normalize(val, max_val):
    if max_val <= EPSILON:
        return 0.0
    return min(1.0, val / max_val)

def compute_fairness(last_run_timestamp, current_time):
    if last_run_timestamp <= 0:
        return 1.0  # New process gets high fairness
    wait_sec = current_time - last_run_timestamp
    return normalize(wait_sec, FAIRNESS_WINDOW_SEC)

def compute_shortness(burst_ema):
    # Inverse of burst length
    # S = 1 / (burst + eps)
    # We normalize this later across all processes in the scheduler, 
    # but initially return the raw inverse.
    return 1.0 / (burst_ema + EPSILON)

def compute_interactivity(io_bytes, cpu_time_sec):
    # Ratio of IO to Total Activity
    # Simple heuristic: heavily IO bound > 0.8
    # Use io_bytes as proxy for IO time if time unavailable?
    # Ref 3 form: I = io_delta / (io_delta + cpu_delta_bytes_equivalent + EPS)
    # Simplified: io_wait / (io_wait + cpu_time) is better if we had io_wait time.
    # But we only have bytes usually.
    # Let's use a byte-equivalent heuristic: 1MB ~ 10ms CPU?
    # For now, let's use the C simulator approach if possible.
    # In C simulator: I = 1.0 / (io_wait_recent + eps) ?? No, that's for shortness.
    # Ref 3 says: I = io_delta / (io_delta + cpu_delta) where units match.
    # Let's stick to the Python implementation I had: io / (io + cpu)
    # But cpu is in seconds?
    # Let's assume io_wait_recent (seconds) is available in snapshot.
    # If not, use bytes.
    # In `models.py` I added `io_wait_recent`.
    # Telemetry needs to populate it.
    pass

def compute_interactivity_from_wait(io_wait_recent_sec, cpu_time_recent_sec):
    total = io_wait_recent_sec + cpu_time_recent_sec
    if total <= EPSILON:
        return 0.0
    return io_wait_recent_sec / total

def compute_priority(nice):
    # Map nice -20..19 to 40..1
    # P = (20 - nice) / 40
    # nice=-20 -> 40/40 = 1.0
    # nice=19 -> 1/40 = 0.025
    return (20 - nice) / 40.0

def compute_aging(rq_wait_ms):
    wait_sec = rq_wait_ms / 1000.0
    return normalize(wait_sec, AGING_WINDOW_SEC)
