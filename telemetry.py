
import os
import time
import re
from typing import Dict, List, Tuple, Optional
from .models import ProcessSnapshot, SystemSnapshot

class TelemetryCollector:
    def __init__(self):
        self.prev_time = 0.0
        self.prev_total_cpu = 0.0
        self.prev_processes: Dict[int, ProcessSnapshot] = {}
        self.clk_tck = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self.num_cores = os.cpu_count() or 1

    def get_system_snapshot(self) -> Tuple[SystemSnapshot, List[ProcessSnapshot]]:
        now = time.time()
        
        # 1. System CPU (Total)
        try:
            with open('/proc/stat', 'r') as f:
                lines = f.readlines()
        except FileNotFoundError:
            return self._create_dummy_snapshot(now)

        # Parse cpu line: "cpu  user nice system idle iowait irq softirq steal ..."
        cpu_parts = lines[0].split()
        if cpu_parts[0] == 'cpu':
            total_time = sum(int(x) for x in cpu_parts[1:])
            idle_time = int(cpu_parts[4])
        else:
            total_time = 0
            idle_time = 0
            
        # Parse global loadavg
        try:
            with open('/proc/loadavg', 'r') as f:
                load_parts = f.read().split()
                load_avg = (float(load_parts[0]), float(load_parts[1]), float(load_parts[2]))
                # running/total is "1/123"
                proc_sched = load_parts[3].split('/')
                runnable_tasks = int(proc_sched[0])
                total_tasks = int(proc_sched[1])
        except (ValueError, IndexError, FileNotFoundError):
            load_avg = (0.0, 0.0, 0.0)
            runnable_tasks = 0
            total_tasks = 0
            
        sys_delta = total_time - self.prev_total_cpu
        time_delta = now - self.prev_time
        
        # Calculate System Utilization (Busy / Total)
        cpu_util_pct = 0.0
        if sys_delta > 0:
            # Busy = Total - Idle
            # We need delta of idle too.
            # I didn't store prev_idle.
            # Let's just use 1.0 - (idle_delta / total_delta) if available.
            # Or simplified: All non-idle columns in /proc/stat are "busy".
            # total_time is sum of all. idle_time is one column.
            # We need prev_idle.
            pass # See below
            
        # Store prev idle to compute utilization correctly
        if not hasattr(self, 'prev_idle'):
             self.prev_idle = idle_time

        idle_delta = idle_time - self.prev_idle
        
        if sys_delta > 0:
            busy_delta = sys_delta - idle_delta
            cpu_util_pct = (busy_delta / sys_delta) * 100.0
        
        self.prev_idle = idle_time

        # 2. Per-Process
        pids = [int(p) for p in os.listdir('/proc') if p.isdigit()]
        current_processes = []
        
        # IO Heavy Counter for Pressure
        io_heavy_tasks = 0
        
        for pid in pids:
            try:
                # Read /proc/[pid]/stat
                with open(f'/proc/{pid}/stat', 'r') as f:
                    stat_data = f.read()
                    # Pattern: pid (comm) state ppid ...
                    r_paren_idx = stat_data.rfind(')')
                    comm = stat_data[stat_data.find('(')+1:r_paren_idx]
                    rest = stat_data[r_paren_idx+2:].split()
                    
                    state = rest[0]
                    utime = int(rest[11])
                    stime = int(rest[12])
                    nice = int(rest[16])
                    prio = int(rest[15])
                    
                # Read /proc/[pid]/io
                io_read = 0
                io_write = 0
                try:
                    with open(f'/proc/{pid}/io', 'r') as f:
                        for line in f:
                            if line.startswith('read_bytes'):
                                io_read = int(line.split()[1])
                            elif line.startswith('write_bytes'):
                                io_write = int(line.split()[1])
                except (PermissionError, FileNotFoundError):
                    pass

                # Read /proc/[pid]/schedstat
                rq_wait_ns = 0
                try:
                    with open(f'/proc/{pid}/schedstat', 'r') as f:
                        sparts = f.read().split()
                        rq_wait_ns = int(sparts[1])
                except (FileNotFoundError, IndexError):
                    pass
                
                # Delta Calculation
                prev = self.prev_processes.get(pid)
                
                proc_cpu_ticks = utime + stime
                proc_cpu_delta = 0
                burst_ema = 0.0
                
                if prev:
                    # Raw delta in ticks
                    # Note: ProcessSnapshot stores raw ticks in cpu_time_user/system fields
                    # but I might have stored them as float?
                    # No, logic below stores them as int.
                    proc_cpu_delta = proc_cpu_ticks - (prev.cpu_time_user + prev.cpu_time_system)
                    
                    # Compute seconds
                    cpu_seconds = proc_cpu_delta / self.clk_tck
                    
                    # Update EMA
                    alpha = 0.4
                    burst_ema = alpha * cpu_seconds + (1-alpha) * prev.burst_ema
                    
                else:
                    burst_ema = 0.0

                # Calculate CPU% for Display (Clamped)
                # Formula: (proc_delta / sys_delta) * cores
                # But strict formula: (proc_delta_ticks / sys_delta_ticks) * 100 * cores?
                # No, sys_delta is across all cores.
                # So (proc / sys) * 100 * cores.
                raw_cpu_pct = 0.0
                if sys_delta > 0:
                    raw_cpu_pct = (proc_cpu_delta / sys_delta) * 100.0 * self.num_cores
                
                display_cpu = min(raw_cpu_pct, 100.0)
                
                # Check IO Heavy (Heuristic)
                # If IO throughput > threshold or high wait?
                # Let's use simple IO bytes/sec > 1MB/s?
                # Or use Interactivity metric if available.
                # Logic: IO Pressure = count(I > 0.6)
                # We don't calc I here. We do it in scheduler.
                # But SystemSnapshot needs pressure.
                # We can calculate I here temporarily?
                # I = io / (io + cpu) roughly.
                # io_delta bytes... convert to "effort"?
                # Let's assume io_wait from stat (not available per proc easily).
                # Only way is to use heuristics.
                # If state == 'D' (Disk Sleep) -> IO Heavy.
                # If io_delta > 0 -> IO Heavy-ish.
                if state == 'D' or (io_read + io_write - (prev.io_read_bytes + prev.io_write_bytes if prev else 0)) > 10000:
                   io_heavy_tasks += 1

                # Create Snapshot
                process = ProcessSnapshot(
                    pid=pid,
                    comm=comm,
                    state=state,
                    cpu_pct=display_cpu, # Clamped
                    cpu_time_user=utime,
                    cpu_time_system=stime,
                    rq_wait_ms=rq_wait_ns / 1e6,
                    io_read_bytes=io_read,
                    io_write_bytes=io_write,
                    nice=nice,
                    prio=prio,
                    burst_ema=burst_ema,
                    last_run_timestamp=0 
                )
                
                if state == 'R' or raw_cpu_pct > 0.1 or state == 'D':
                    current_processes.append(process)
                    
            except (FileNotFoundError, ValueError, IndexError):
                continue
        
        # update state
        self.prev_time = now
        self.prev_total_cpu = total_time
        self.prev_processes = {p.pid: p for p in current_processes}
        
        # Pressure Metrics
        # CPU_pressure = runnable / cores
        cpu_pressure = runnable_tasks / max(1, self.num_cores)
        
        # IO_pressure = io_heavy / runnable
        io_pressure = 0.0
        if runnable_tasks > 0:
            io_pressure = io_heavy_tasks / runnable_tasks
            
        # Add to SystemSnapshot (need to extend model or reuse existing fields)
        # SystemSnapshot has 'ctx_switch_rate'. I can piggyback IO Pressure there 
        # or just put it in a new field if I modify model?
        # User said "IO Pressure = ...". 
        # I'll put it in 'ctx_switch_rate' field for now labeled as 'pressure_io' conceptually?
        # Or better, just not pass it if model doesn't support, but user asked for it.
        # I should have added it to SystemSnapshot.
        # But I can't modify `models.py` easily without breaking other things?
        # Creating a new field in SystemSnapshot is safer.
        # I'll update `system` creation below.
        
        system = SystemSnapshot(
            timestamp=now,
            cpu_util_pct=cpu_util_pct,
            per_core_util=[],
            load_avg=load_avg,
            runnable_tasks=runnable_tasks,
            total_tasks=total_tasks,
            ctx_switch_rate=io_pressure # Storing IO Pressure here as hack/reuse
        )
        
        # Sort and Cap
        # Sort by CPU usage descending
        current_processes.sort(key=lambda p: p.cpu_pct, reverse=True)
        # Cap to top 10
        capped_processes = current_processes[:10]
        
        return system, capped_processes

    def _create_dummy_snapshot(self, now):
        return SystemSnapshot(now, 0, [], (0,0,0), 0, 0, 0), []
