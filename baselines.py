
from typing import List, Optional, Tuple
from .models import ProcessSnapshot

class BaselineScheduler:
    def __init__(self, mode: str):
        self.mode = mode.upper()
        self.rr_queue: List[int] = []  # PIDs
        self.last_selected_pid = -1

    def select_next(self, processes: List[ProcessSnapshot], current_time: float) -> Tuple[Optional[ProcessSnapshot], str]:
        if not processes:
            return None, "No processes"

        runnable = [p for p in processes if p.state == 'R']
        if not runnable:
            return None, "No runnable processes"

        if self.mode == 'FCFS':
            # FCFS: Sort by start time (approx arrival)
            # Linux doesn't give easy "arrival in ready queue" time without schedstats
            # We can use process start time or last_run_timestamp as proxy
            # Let's use last_run_timestamp (longest waiting)
            selected = min(runnable, key=lambda p: p.last_run_timestamp)
            return selected, "Earliest Arrival"

        elif self.mode == 'RR':
            # Manage Queue
            active_pids = set(p.pid for p in runnable)
            
            # Remove stale
            self.rr_queue = [pid for pid in self.rr_queue if pid in active_pids]
            
            # Add new
            for p in runnable:
                if p.pid not in self.rr_queue:
                    self.rr_queue.append(p.pid)
            
            # Rotate if last selected is still at head (simple simulation)
            if self.rr_queue:
                # Pick head
                pid = self.rr_queue[0]
                # Rotate for next time (simulating quantum expiry)
                self.rr_queue.pop(0)
                self.rr_queue.append(pid)
                
                # Find proc
                selected = next((p for p in runnable if p.pid == pid), None)
                if selected:
                    return selected, "Round Robin Next"
            
            return runnable[0], "RR Fallback"

        elif self.mode == 'SJF':
            # Shortest Job First: Min burst_ema
            # Filter 0 bursts to avoid issues? No, 0 is shortest.
            selected = min(runnable, key=lambda p: p.burst_ema if p.burst_ema > 0 else 999)
            return selected, f"Shortest Burst ({selected.burst_ema:.2f}s)"

        elif self.mode == 'PRIO':
            # Priority: Min nice (Max priority)
            selected = min(runnable, key=lambda p: p.nice)
            return selected, f"High Priority (Nice {selected.nice})"

        return None, "Unknown Mode"
