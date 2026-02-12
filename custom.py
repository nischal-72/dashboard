
import random
import time
from typing import List, Tuple
from .models import ProcessSnapshot, SystemSnapshot

class SyntheticWorkloadGenerator:
    def __init__(self):
        self.processes: List[ProcessSnapshot] = []
        self.current_time = 0.0
        self.load_avg = (0.5, 0.5, 0.5)
        self.num_cores = 1
        self._init_processes()

    def _init_processes(self):
        # Create 10 processes with diverse profiles to trigger different metrics
        # PIDs 1000-1009
        profiles = [
            # Low Priority CPU Hogs (Should trigger Fairness/Aging if starved)
            ("compile", "R", 50, 10, 0.1),   
            ("render", "R", 40, 5, 0.1), 
            
            # Interactive (Should trigger Interactivity & Priority)
            ("browser", "S", 5, 0, 0.8),   
            ("editor", "S", 2, 0, 0.9),     
            ("xorg", "S", 3, -5, 0.8), # High Prio
            
            # IO Heavy (Should trigger Interactivity)
            ("db_main", "D", 10, 0, 0.5),   
            ("backup", "D", 15, 10, 0.6),
            
            # Bursty Background (Should trigger Shortness)
            ("cron", "S", 1, 19, 0.9),       
            ("index", "S", 8, 10, 0.7),      
            ("update", "R", 20, 0, 0.2)       
        ]
        
        for i, (comm, state, burst_scale, nice, sleep_prob) in enumerate(profiles):
            p = ProcessSnapshot(
                pid=1000+i,
                comm=comm,
                state=state,
                cpu_pct=0.0,
                nice=nice,
                prio=20+nice,
                burst_ema=random.uniform(0.1, burst_scale/10.0),
                rq_wait_ms=0.0,
                io_read_bytes=0, # Init
                io_write_bytes=0
            )
            # Internal state for simulation
            p._remaining_burst = p.burst_ema
            p._profile_burst_scale = burst_scale
            p._sleep_prob = sleep_prob # Probability to sleep after burst
            self.processes.append(p)

    def step(self, delta_sec: float, selected_pid: int = -1) -> Tuple[SystemSnapshot, List[ProcessSnapshot]]:
        self.current_time += delta_sec
        
        active_processes = []
        for p in self.processes:
            # Simulate State Transitions
            if p.state == 'S' or p.state == 'D':
                # Random wakeup based on "Interactive" profile
                # Higher sleep_prob means they sleep MORE, so wakeup prob is inverse?
                # No, let's keep it simple: 20% chance to wake up per tick
                if random.random() < 0.3:
                    p.state = 'R'
                    p.rq_wait_ms = 0 # Just woke up
            
            if p.state == 'R':
                # Increase wait time for everyone not running
                if p.pid != selected_pid:
                    p.rq_wait_ms += delta_sec * 1000.0
                else:
                    # Running process
                    p.cpu_pct = 100.0 / self.num_cores
                    # Decrease burst
                    if hasattr(p, '_remaining_burst'):
                        p._remaining_burst -= delta_sec
                        if p._remaining_burst <= 0:
                            # Burst done
                            # Decide to sleep or new burst based on profile
                            if random.random() < p._sleep_prob:
                                p.state = 'S' # Block
                                # Simulate usage if IO bound
                                if p.comm in ['db_main', 'backup']:
                                    p.state = 'D'
                                    p.io_read_bytes += random.randint(1000, 100000)
                                    p.io_write_bytes += random.randint(500, 50000)
                            else:
                                p.state = 'R' # Continue (CPU bound)
                                
                            # Reset burst
                            p._remaining_burst = random.uniform(0.1, p._profile_burst_scale/10.0)
                            # Update EMA
                            p.burst_ema = 0.4 * p._remaining_burst + 0.6 * p.burst_ema
                    
                active_processes.append(p)
        
        # System Snapshot
        runnable = len([p for p in self.processes if p.state == 'R'])
        
        # IO Pressure Simulation
        io_heavy = len([p for p in self.processes if p.state == 'D' or p.comm in ['backup', 'db_worker']])
        io_pressure = io_heavy / (runnable or 1)
        if runnable == 0: io_pressure = 0
        
        system = SystemSnapshot(
            timestamp=self.current_time,
            cpu_util_pct=runnable * 10.0, # Fake utilization
            per_core_util=[],
            load_avg=(runnable/2, runnable/2, runnable/2),
            runnable_tasks=runnable,
            total_tasks=len(self.processes),
            ctx_switch_rate=io_pressure
        )
        
        return system, active_processes
