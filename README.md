# System Health Monitor

A simple Python tool that checks CPU, memory, disk space and network connectivity,
then writes a report with charts and a short incident log.

[See a sample report](https://castrodevv.github.io/system-health-monitor/)

## Features
- CPU and memory usage over time, with a line chart and a limit line
- Disk space for each drive, with usage bars
- Network check: connects to two public DNS servers and reports UP or PROBLEM with response time
- Incident log written as plain notes, like a shift handoff
- CSV log you can open in Excel

## Run it
    pip install -r requirements.txt
    python health_monitor.py --samples 12 --interval 1

Then open `docs/index.html` in a browser. Alert limits are at the top of `health_monitor.py`.
