
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.widgets import Header, Footer, Static, DataTable, Label
from textual.reactive import reactive
import psutil

class HeaderBar(Static):
    """Top header with system info."""
    def __init__(self, refresh_interval: float):
        super().__init__()
        self.interval = refresh_interval

    def update_header(self, mode: str, interval: float):
        self.interval = interval
        self.update(f"[bold]AMMWCS Shadow Scheduler[/] | Mode: [yellow]{mode}[/] | Interval: {interval:.1f}s")

class SystemPanel(Static):
    """Panel for system-wide metrics."""
    def update_system(self, system):
        cpu_bar = "█" * int(system.cpu_util_pct / 5) + "░" * (20 - int(system.cpu_util_pct / 5))
        load_str = f"{system.load_avg[0]:.2f}, {system.load_avg[1]:.2f}, {system.load_avg[2]:.2f}"
        
        content = (
            f"[bold]CPU Util:[/] {system.cpu_util_pct:5.1f}% [{cpu_bar}]\n"
            f"[bold]Load Avg:[/] {load_str}\n"
            f"[bold]Tasks:[/] {system.runnable_tasks} run / {system.total_tasks} tot"
        )
        self.update(content)

class WeightsPanel(Static):
    """Panel for AMMWCS weights."""
    def update_weights(self, weights: dict, adaptive: bool):
        mode = "[green]Adaptive[/]" if adaptive else "[red]Fixed[/]"
        # Simple bar chart
        bars = []
        for k, v in weights.items():
            bar_len = int(v * 20)
            bar = "█" * bar_len
            bars.append(f"{k}: {v:.2f} {bar}")
            
        content = f"[bold]Weights ({mode}):[/]\n" + "\n".join(bars)
        self.update(content)

class PressurePanel(Static):
    """Panel for pressure metrics."""
    def update_pressure(self, system):
        cores = len(system.per_core_util) or 1
        pressure_cpu = system.runnable_tasks / cores
        pressure_io = system.ctx_switch_rate # Hack: we stored IO pressure here
        
        color_cpu = "red" if pressure_cpu > 1.0 else "green"
        color_io = "red" if pressure_io > 0.5 else "green"
        
        content = (
            f"[bold]CPU Pressure:[/] [{color_cpu}]{pressure_cpu:.2f}[/]\n"
            f"[bold]I/O Pressure:[/] [{color_io}]{pressure_io:.2f}[/]"
        )
        self.update(content)

class SchedulerBanner(Static):
    """Banner showing the scheduling decision."""
    def update_decision(self, process):
        if not process:
            self.update("[bold red]No Process Selected[/]")
            return
            
        content = (
            f"→ [bold green]AMMWCS would schedule:[/] PID {process.pid} ({process.comm})\n"
            f"   [bold]Reason:[/] {process.reason}\n"
            f"   [bold]Score:[/] {process.score:.2f}"
        )
        self.update(content)

class BaselineBanner(Static):
    """Banner showing baseline decision."""
    def update_decision(self, process, method_name):
        if not process:
            self.update(f"[bold red]{method_name} would schedule: None[/]")
            return
            
        content = (
            f"→ [bold blue]{method_name} would schedule:[/] PID {process.pid} ({process.comm})\n"
            f"   [bold]Reason:[/] {process.baseline_reason}"
        )
        self.update(content)

class ProcessTable(DataTable):
    """Table listing processes."""
    COLS = ["PID", "COMM", "STATE", "CPU%", "RQ_WAIT", "SCORE", "REASON", "BASE_R", "BASE_REASON"]
    
    def on_mount(self):
        self.add_columns(*self.COLS)
        self.cursor_type = "row"

    def update_processes(self, processes, top_n=10):
        self.clear()
        for i, p in enumerate(processes[:top_n]):
            self.add_row(
                str(p.pid),
                p.comm,
                p.state,
                f"{p.cpu_pct:.1f}",
                f"{p.rq_wait_ms:.0f}ms",
                f"{p.score:.2f}",
                p.reason,
                f"{p.baseline_rank}",
                p.baseline_reason
            )

class FooterBar(Static):
    """Footer with hints."""
    def __init__(self):
        super().__init__()
        self.update_footer(adaptive=True, baseline="RR")

    def update_footer(self, adaptive: bool, baseline: str):
        a_status = "OFF" if adaptive else "ON" # Toggle action
        self.update(
            f"[bold]q[/]:Quit [bold]Space[/]:Step [bold]p[/]:Pause "
            f"[bold]a[/]:Adaptive({a_status}) [bold]b[/]:Base({baseline}) [bold]m[/]:Mode"
        )
