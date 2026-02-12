
import sys
from .app import DashboardApp
import argparse

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="telemetry", choices=["telemetry", "custom"], help="Source of process data")
    parser.add_argument("--baseline", default="RR", choices=["RR", "FCFS", "SJF", "PRIO"], help="Baseline scheduler to compare")
    args = parser.parse_args()
    
    app = DashboardApp(mode=args.mode, baseline=args.baseline)
    app.run()

if __name__ == "__main__":
    main()
