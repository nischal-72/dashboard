
import sys
import argparse
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.binding import Binding

from .telemetry import TelemetryCollector
from .custom import SyntheticWorkloadGenerator
from .scheduler import AMMWCSScheduler
from .ui.widgets import (
    HeaderBar, SystemPanel, WeightsPanel, PressurePanel, 
    SchedulerBanner, BaselineBanner, ProcessTable, FooterBar
)

class DashboardApp(App):
    CSS = """
    Screen {
        layout: vertical;
    }
    #main_container {
        layout: horizontal;
        height: 1fr;
    }
    #left_panel {
        width: 30%;
        height: 100%;
    }
    #right_panel {
        width: 70%;
        height: 100%;
    }
    WeightsPanel {
        height: 40%;
        border: solid green;
    }
    SystemPanel {
        height: 30%;
        border: solid blue;
    }
    PressurePanel {
        height: 30%;
        border: solid red;
    }
    SchedulerBanner {
        height: auto;
        border: solid yellow;
        padding: 1;
    }
    BaselineBanner {
        height: auto;
        border: solid cyan;
        padding: 1;
    }
    ProcessTable {
        height: 1fr;
        border: solid white;
    }
    """
    
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh_data", "Refresh"),
        Binding("space", "step", "Step (Pause)"), # New binding
        Binding("a", "toggle_adaptive", "Adaptive"),
        Binding("b", "cycle_baseline", "Baseline"),
        Binding("m", "toggle_mode", "Mode"),
        Binding("p", "toggle_pause", "Pause")
    ]

    def __init__(self, mode='telemetry', baseline='RR'):
        super().__init__()
        self.mode = mode
        self.baseline_mode = baseline
        self.paused = False
        
        # Init components
        self.scheduler = AMMWCSScheduler(adaptive=True, baseline_mode=baseline)
        self._init_collector()
        
    def _init_collector(self):
        if self.mode == 'telemetry':
            self.collector = TelemetryCollector()
        else:
            self.collector = SyntheticWorkloadGenerator()

    def compose(self) -> ComposeResult:
        yield HeaderBar(0.5)
        
        with Horizontal(id="main_container"):
            with Vertical(id="left_panel"):
                yield SystemPanel()
                yield PressurePanel()
                yield WeightsPanel()
            
            with Vertical(id="right_panel"):
                yield SchedulerBanner()
                yield BaselineBanner()
                yield ProcessTable()
        
        yield FooterBar()

    def on_mount(self):
        self.header = self.query_one(HeaderBar)
        self.system = self.query_one(SystemPanel)
        self.weights = self.query_one(WeightsPanel)
        self.pressure = self.query_one(PressurePanel)
        self.banner_amm = self.query_one(SchedulerBanner)
        self.banner_base = self.query_one(BaselineBanner)
        self.table = self.query_one(ProcessTable)
        self.footer = self.query_one(FooterBar)
        
        self.set_interval(0.5, self.on_timer_tick)

    def on_timer_tick(self):
        if not self.paused:
            self.tick()

    def tick(self):
        # 1. Collect
        if self.mode == 'custom':
            # Custom uses .step(delta)
            system, processes = self.collector.step(0.5, getattr(self, 'last_selected_pid', -1))
        else:
            # Telemetry uses .get_snapshot()
            system, processes = self.collector.get_system_snapshot()
            
        # 2. Score
        scored = self.scheduler.score_processes(processes, system)
        
        # 3. Adapt Weights
        self.scheduler.update_weights(system, processes)
        
        # 4. Make Decision
        selected = scored[0] if scored else None
        self.last_selected_pid = selected.pid if selected else -1
        
        baseline_selected = next((p for p in scored if p.baseline_score > 0), None)
        
        # 5. Update UI
        self.header.update_header(self.mode, 0.5)
        self.system.update_system(system)
        self.pressure.update_pressure(system)
        self.weights.update_weights(self.scheduler.weights, self.scheduler.adaptive)
        
        self.banner_amm.update_decision(selected)
        self.banner_base.update_decision(baseline_selected, self.scheduler.baseline.mode)
        
        self.table.update_processes(scored, top_n=10)

    def action_refresh_data(self):
        self.tick()
        
    def action_step(self):
        self.paused = True # Force pause on manual step
        self.tick()
    
    def action_toggle_adaptive(self):
        self.scheduler.adaptive = not self.scheduler.adaptive
        self.footer.update_footer(self.scheduler.adaptive, self.scheduler.baseline.mode)

    def action_cycle_baseline(self):
        modes = ['RR', 'SJF', 'PRIO', 'FCFS']
        curr = self.scheduler.baseline.mode
        try:
            idx = modes.index(curr)
            new_mode = modes[(idx + 1) % len(modes)]
        except ValueError:
            new_mode = 'RR'
        self.scheduler.set_baseline(new_mode)
        self.footer.update_footer(self.scheduler.adaptive, new_mode)
        self.tick() 

    def action_toggle_mode(self):
        self.mode = 'custom' if self.mode == 'telemetry' else 'telemetry'
        self._init_collector()
        self.header.update_header(self.mode, 0.5)

    def action_toggle_pause(self):
        self.paused = not self.paused

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="telemetry", choices=["telemetry", "custom"])
    parser.add_argument("--baseline", default="RR", choices=["RR", "FCFS", "SJF", "PRIO"])
    args = parser.parse_args()
    
    app = DashboardApp(mode=args.mode, baseline=args.baseline)
    app.run()
