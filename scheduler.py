
import time
from typing import List, Dict, Optional
from .models import ProcessSnapshot, SystemSnapshot
from . import metrics as m
from .baselines import BaselineScheduler

class AMMWCSScheduler:
    def __init__(self, adaptive=True, baseline_mode='RR'):
        self.adaptive = adaptive
        self.weights = {
            'w_fair': 0.2, 'w_short': 0.2, 'w_inter': 0.2, 'w_prio': 0.2, 'w_age': 0.2
        }
        self.last_adapt_time = 0
        self.adapt_interval = 0.5
        self.baseline = BaselineScheduler(baseline_mode)
        
    def set_baseline(self, mode: str):
        self.baseline = BaselineScheduler(mode)

    def score_processes(self, processes: List[ProcessSnapshot], system: SystemSnapshot) -> List[ProcessSnapshot]:
        current_time = system.timestamp
        runnable = [p for p in processes if p.state == 'R']
        
        # Max values for normalization
        max_rq_wait = max((p.rq_wait_ms for p in runnable), default=1.0)
        # Normalize rq_wait to seconds for fairness calculation
        # rq_wait_ms / 1000
        
        for p in processes:
            if p.state != 'R':
                p.score = 0
                p.reason = f"State {p.state}"
                continue
                
            # Compute Raw Metrics
            # F: Fairness (Wait time)
            # p.last_run_timestamp is updated by telemetry when it sees it running?
            # Or simplified: use rq_wait_ms directly if available?
            # Telemetry gives rq_wait_ms.
            # Fairness = rq_wait_ms / 300ms (window)
            p.metric_f = m.normalize(p.rq_wait_ms / 1000.0, m.FAIRNESS_WINDOW_SEC)
            
            # S: Shortness (1/burst)
            # burst_ema should be in seconds.
            p.metric_s = m.compute_shortness(p.burst_ema)
            
            # I: Interactivity
            # based on IO vs CPU
            # We need cpu_time_delta?
            # Let's assume simpler heuristics for now or reuse existing fields
            p.metric_i = 0.5 # Placeholder until telemetry provides better IO/CPU ratio
            if p.io_read_bytes > 0 or p.io_write_bytes > 0:
                 p.metric_i = 0.8 # Boost if generating IO
            
            # P: Priority
            p.metric_p = m.compute_priority(p.nice)
            
            # A: Aging
            p.metric_a = m.compute_aging(p.rq_wait_ms)
            
            # Weighted Score
            p.score = (
                self.weights['w_fair'] * p.metric_f +
                self.weights['w_short'] * p.metric_s +
                self.weights['w_inter'] * p.metric_i +
                self.weights['w_prio'] * p.metric_p +
                self.weights['w_age'] * p.metric_a
            )
            
            # Determine Dominant Reason
            components = {
                "fairness": self.weights['w_fair'] * p.metric_f,
                "shortness": self.weights['w_short'] * p.metric_s,
                "interactivity": self.weights['w_inter'] * p.metric_i,
                "priority": self.weights['w_prio'] * p.metric_p,
                "aging": self.weights['w_age'] * p.metric_a
            }
            # Add small random noise to break ties? No, deterministic is better.
            dominant = max(components, key=components.get)
            p.reason = f"High {dominant} ({components[dominant]:.2f})"

        # Normalize S metric across processes (as per plan)?
        # Plan says S_i = raw_Si / max_raw_S.
        # Let's do that for correctness.
        max_s = max((p.metric_s for p in runnable), default=1.0)
        if max_s > 1e-6:
            for p in runnable:
                p.metric_s /= max_s
                # Recompute score
                p.score = (
                    self.weights['w_fair'] * p.metric_f +
                    self.weights['w_short'] * p.metric_s +
                    self.weights['w_inter'] * p.metric_i +
                    self.weights['w_prio'] * p.metric_p +
                    self.weights['w_age'] * p.metric_a
                )
                
        # Compare with Baseline
        baseline_pick, baseline_reason = self.baseline.select_next(processes, current_time)
        
        # Mark baseline selection
        for p in processes:
            if baseline_pick and p.pid == baseline_pick.pid:
                p.baseline_score = 1.0 # Selected
                p.baseline_reason = baseline_reason
                p.baseline_rank = 1
            else:
                p.baseline_score = 0.0
                p.baseline_reason = ""
                p.baseline_rank = 2

        # Sort by AMMWCS Score
        processes.sort(key=lambda p: p.score, reverse=True)
        return processes

    def update_weights(self, system: SystemSnapshot, processes: List[ProcessSnapshot] = None):
        if not self.adaptive:
            return
            
        now = time.time()
        if now - self.last_adapt_time < self.adapt_interval:
            return
            
        self.last_adapt_time = now
        
        # Signals
        cpu_pressure = system.runnable_tasks / (len(system.per_core_util) or 1)
        
        # Adapt
        target = self.weights.copy()
        
        # CPU Pressure -> Increase Shortness (Throughput)
        if cpu_pressure > 1.5:
            target['w_short'] += 0.02
            target['w_fair'] -= 0.01
            target['w_inter'] -= 0.01

        # High Wait Times -> Increase Fairness (Use max_rq_wait if available)
        max_wait_ms = 0
        if processes:
            # Check only R state or all? Telemetry gives rq_wait for all.
            # Use max rq_wait of R processes usually, or anyone waiting.
            max_wait_ms = max((p.rq_wait_ms for p in processes if p.state == 'R'), default=0)
            
        if max_wait_ms > 500: # If anyone waiting > 500ms
            target['w_fair'] += 0.03 # Stronger push than pressure
            target['w_short'] -= 0.01
            target['w_prio'] -= 0.01

        # Return to Baseline (Decay) if signals are weak
        if cpu_pressure <= 1.0 and max_wait_ms < 200:
             for k in target:
                target[k] += (0.2 - target[k]) * 0.05

        # Clamp and Normalize
        # 1. Clamp to [0.05, 1.0] to prevent negative or zero weights
        min_w = 0.05
        for k in target:
            target[k] = max(min_w, target[k])
            
        # 2. Normalize to sum = 1.0
        total = sum(target.values())
        if total > 0:
            for k in target:
                target[k] /= total
                
        # 3. Apply with EMA to smooth transitions
        alpha = 0.2
        for k in self.weights:
            self.weights[k] = alpha * target[k] + (1 - alpha) * self.weights[k]

