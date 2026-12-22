"""System Health Monitor
Takes a few samples of CPU, memory, disk and network health,
then writes a report with charts and a short incident log.

Run:  python health_monitor.py --samples 12 --interval 1
"""
import argparse, csv, html, os, platform, socket, time
from datetime import datetime
import psutil

# Alert limits (percent). Change these to match your own machine.
CPU_LIMIT, MEM_LIMIT, DISK_LIMIT = 85, 85, 90
# Network check: can we open a connection to these servers?
HOSTS = [("Cloudflare DNS", "1.1.1.1", 53), ("Google DNS", "8.8.8.8", 53)]


def check_host(host, port, timeout=2):
    """Try to connect. Return how many milliseconds it took, or None if it failed."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return (time.perf_counter() - start) * 1000
    except OSError:
        return None


def read_disks():
    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            use = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue  # skip drives we can't read (like an empty CD drive)
        disks.append({"mount": part.mountpoint, "pct": use.percent,
                      "free_gb": use.free / 1e9, "total_gb": use.total / 1e9})
    return disks


def collect(samples, interval):
    rows = []
    for n in range(samples):
        cpu = psutil.cpu_percent(interval=interval)   # waits `interval` seconds, so it measures real use
        rows.append({"time": datetime.now().strftime("%H:%M:%S"),
                     "cpu": cpu,
                     "mem": psutil.virtual_memory().percent,
                     "net": [check_host(h, p) for _, h, p in HOSTS]})
        print(f"sample {n + 1}/{samples}: cpu {cpu}%  mem {rows[-1]['mem']}%")
    return rows


def find_alerts(rows, disks):
    """Turn numbers into plain sentences, like notes you'd leave for the next shift."""
    alerts = []
    for r in rows:
        if r["cpu"] > CPU_LIMIT:
            alerts.append((r["time"], "WARN", f"CPU at {r['cpu']}% (limit {CPU_LIMIT}%)"))
        if r["mem"] > MEM_LIMIT:
            alerts.append((r["time"], "WARN", f"Memory at {r['mem']}% (limit {MEM_LIMIT}%)"))
    for i, (name, _, _) in enumerate(HOSTS):   # one note per server, not one per sample
        failed = sum(1 for r in rows if r["net"][i] is None)
        if failed:
            alerts.append(("run", "CRITICAL", f"Could not reach {name} in {failed} of {len(rows)} checks"))
    for d in disks:
        if d["pct"] > DISK_LIMIT:
            alerts.append(("now", "WARN", f"Disk {d['mount']} is {d['pct']}% full (limit {DISK_LIMIT}%)"))
    return alerts


def line_chart(values, limit, color):
    """Draw a simple line chart as SVG. 0 to 100 percent."""
    w, h = 520, 140
    step = w / max(len(values) - 1, 1)
    pts = " ".join(f"{i * step:.1f},{h - v / 100 * h:.1f}" for i, v in enumerate(values))
    y = h - limit / 100 * h
    return (f'<svg viewBox="-5 -5 {w + 10} {h + 10}" class="chart">'
            f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="#c0392b" stroke-dasharray="5 4"/>'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3"/></svg>')


def disk_bars(disks):
    out = ""
    for d in disks:
        color = "#c0392b" if d["pct"] > DISK_LIMIT else "#2a9d8f"
        out += (f'<p>{html.escape(d["mount"])} - {d["pct"]}% used, '
                f'{d["free_gb"]:.0f} GB free of {d["total_gb"]:.0f} GB</p>'
                f'<div class="bar"><div style="width:{d["pct"]}%;background:{color}"></div></div>')
    return out or "<p>No disks found.</p>"


def network_table(rows):
    out = "<table><tr><th>Server</th><th>Status</th><th>Average response</th></tr>"
    for i, (name, host, _) in enumerate(HOSTS):
        times = [r["net"][i] for r in rows if r["net"][i] is not None]
        up = len(times) == len(rows)
        avg = f"{sum(times) / len(times):.0f} ms" if times else "no response"
        out += f"<tr><td>{name} ({host})</td><td class='{'ok' if up else 'bad'}'>{'UP' if up else 'PROBLEM'}</td><td>{avg}</td></tr>"
    return out + "</table>"


def build_report(rows, disks, alerts):
    avg = lambda key: sum(r[key] for r in rows) / len(rows)
    log = "".join(f"<li><b>{t}</b> {lvl}: {html.escape(msg)}</li>" for t, lvl, msg in alerts) \
          or "<li>No alerts. Everything stayed inside its limits.</li>"
    status = "ALL CLEAR" if not alerts else f"{len(alerts)} ALERT(S)"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>System Health Report</title>
<style>
 body{{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:auto;padding:20px;background:#f4f7f7;color:#173039}}
 section{{background:#fff;border:1px solid #d5dfe0;border-radius:10px;padding:14px 18px;margin:14px 0}}
 .chart{{width:100%}} .bar{{background:#e3eaea;height:16px;border-radius:8px;overflow:hidden}} .bar div{{height:100%}}
 table{{width:100%;border-collapse:collapse}} td,th{{text-align:left;padding:6px;border-bottom:1px solid #e3eaea}}
 .ok{{color:#1b7f55;font-weight:700}} .bad{{color:#c0392b;font-weight:700}}
</style></head><body>
<h1>System Health Report</h1>
<p>{platform.system()} &middot; {datetime.now():%Y-%m-%d %H:%M} &middot; {len(rows)} samples &middot; <b>{status}</b></p>
<section><h2>CPU usage</h2>{line_chart([r['cpu'] for r in rows], CPU_LIMIT, '#e4572e')}
<p>Average {avg('cpu'):.0f}%. Red dashes mark the {CPU_LIMIT}% limit.</p></section>
<section><h2>Memory usage</h2>{line_chart([r['mem'] for r in rows], MEM_LIMIT, '#3a7bd5')}
<p>Average {avg('mem'):.0f}%. Red dashes mark the {MEM_LIMIT}% limit.</p></section>
<section><h2>Disk space</h2>{disk_bars(disks)}</section>
<section><h2>Network connectivity</h2>{network_table(rows)}</section>
<section><h2>Incident log</h2><ul>{log}</ul></section>
<p>Sample data from one run. Run the script yourself to see your own computer.</p>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=12)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--out", default="docs/index.html")
    args = ap.parse_args()
    if args.samples < 1:
        ap.error("--samples must be at least 1")

    rows = collect(args.samples, args.interval)
    disks = read_disks()
    alerts = find_alerts(rows, disks)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)   # make the folder if it's missing
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(build_report(rows, disks, alerts))
    with open("health_log.csv", "w", newline="", encoding="utf-8") as f:   # open this one in Excel
        w = csv.writer(f)
        w.writerow(["time", "cpu_pct", "mem_pct"] + [f"{n}_ms" for n, _, _ in HOSTS])
        for r in rows:
            w.writerow([r["time"], r["cpu"], r["mem"]] + [("" if v is None else round(v)) for v in r["net"]])
    print(f"Wrote {args.out} and health_log.csv. Alerts: {len(alerts)}")


if __name__ == "__main__":
    main()
