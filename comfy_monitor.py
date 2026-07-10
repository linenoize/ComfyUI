#!/usr/bin/env python
"""comfy_monitor.py - live resource monitor for a running ComfyUI server.

Watches the things that actually make this machine sluggish when ComfyUI runs on a
16 GB card: GPU VRAM (and whether a model has spilled to system RAM), system RAM,
and - the usual culprit for whole-system lag - Windows pagefile (swap) activity.

Run (uses the repo venv so psutil is available):
    venv/Scripts/python.exe comfy_monitor.py                 # live dashboard, 2s refresh
    venv/Scripts/python.exe comfy_monitor.py --interval 1    # faster refresh
    venv/Scripts/python.exe comfy_monitor.py --log run.csv   # also append a CSV log
    venv/Scripts/python.exe comfy_monitor.py --once          # print one snapshot and exit

Ctrl+C to stop. The CSV log lets you look back and correlate a sluggish moment with
what ComfyUI was doing (VRAM full? paging? big queue?).
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
import urllib.request

try:
    import psutil
except ImportError:
    sys.exit("psutil not found. Run with the repo venv:\n"
             "  venv/Scripts/python.exe comfy_monitor.py")

SERVER = "http://127.0.0.1:8188"
GB = 1024 ** 3


def nvidia_smi(query, extra=None):
    """Run nvidia-smi with a --query-* and return CSV rows (list of value-lists)."""
    cmd = ["nvidia-smi", f"--query-{query[0]}={query[1]}",
           "--format=csv,noheader,nounits"]
    if extra:
        cmd += extra
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    rows = []
    for line in out.strip().splitlines():
        rows.append([c.strip() for c in line.split(",")])
    return rows


def gpu_stats():
    """Return dict with util%, vram used/total (GB), temp, power, and per-PID vram."""
    g = {"ok": False}
    rows = nvidia_smi(("gpu", "utilization.gpu,memory.used,memory.total,"
                              "temperature.gpu,power.draw,power.limit"))
    if rows:
        u, mu, mt, temp, pw, pl = rows[0]
        g.update(ok=True, util=float(u), vram_used=float(mu) / 1024,
                 vram_total=float(mt) / 1024, temp=float(temp),
                 power=float(pw), power_limit=float(pl))
    procs = {}
    for row in nvidia_smi(("compute-apps", "pid,used_memory")):
        # used_memory is often "[N/A]" on Windows WDDM; keep the pid, skip the value
        if len(row) == 2 and row[0].isdigit():
            try:
                procs[int(row[0])] = float(row[1]) / 1024  # GB
            except ValueError:
                procs[int(row[0])] = None
    g["procs"] = procs
    return g


def find_comfy():
    """Locate the ComfyUI server process (main.py). Returns psutil.Process or None."""
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
        except Exception:
            continue
        if "main.py" in cmd and ("--port" in cmd or "ComfyUI" in cmd):
            return p
    return None


def comfy_queue():
    """Return (running, pending) job counts, or (None, None) if unreachable."""
    try:
        with urllib.request.urlopen(f"{SERVER}/queue", timeout=2) as r:
            q = json.load(r)
        return len(q.get("queue_running", [])), len(q.get("queue_pending", []))
    except Exception:
        return None, None


def bar(frac, width=20):
    frac = max(0.0, min(1.0, frac))
    filled = int(frac * width)
    return "#" * filled + "-" * (width - filled)


def diagnose(vm, sw, gpu, comfy_rss_gb, swap_rate):
    """Return list of (level, message) warnings about likely sluggishness causes."""
    warns = []
    if swap_rate > 5:  # MB/s sustained pagefile traffic = whole-system lag
        warns.append(("CRIT", f"Pagefile is actively thrashing ({swap_rate:.0f} MB/s) "
                              "- THIS is what makes the whole PC sluggish."))
    elif sw.percent > 40:
        warns.append(("WARN", f"Pagefile {sw.percent:.0f}% used ({sw.used/GB:.1f} GB) "
                              "- Windows is paging to disk."))
    if vm.percent > 92:
        warns.append(("CRIT", f"System RAM {vm.percent:.0f}% full "
                              f"({vm.available/GB:.1f} GB free) - paging imminent."))
    elif vm.percent > 85:
        warns.append(("WARN", f"System RAM {vm.percent:.0f}% full."))
    if gpu.get("ok") and gpu["vram_used"] / gpu["vram_total"] > 0.95:
        extra = ""
        if comfy_rss_gb and comfy_rss_gb > gpu["vram_total"]:
            extra = " and the model has spilled into system RAM (offloading = slow)"
        warns.append(("WARN", f"VRAM {gpu['vram_used']:.1f}/{gpu['vram_total']:.0f} GB "
                             f"nearly full{extra}."))
    return warns


CSV_FIELDS = ["ts", "gpu_util", "vram_used_gb", "vram_total_gb", "gpu_temp",
              "gpu_power", "cpu_pct", "ram_used_gb", "ram_total_gb", "ram_pct",
              "swap_used_gb", "swap_pct", "swap_rate_mbs", "disk_read_mbs",
              "disk_write_mbs", "comfy_rss_gb", "comfy_vram_gb", "q_running", "q_pending"]


def snapshot(prev):
    """Collect one reading. prev holds counters for computing rates. Returns (dict, prev)."""
    now = time.time()
    gpu = gpu_stats()
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    cpu = psutil.cpu_percent(interval=None)
    dio = psutil.disk_io_counters()
    comfy = find_comfy()
    comfy_rss = comfy.memory_info().rss / GB if comfy else 0.0
    comfy_vram = gpu.get("procs", {}).get(comfy.pid) if comfy else None  # None = WDDM hid it
    qr, qp = comfy_queue()

    dt = now - prev.get("t", now) or 1e-9
    swap_rate = max(0.0, (sw.used - prev.get("swap_used", sw.used)) / dt / (1024**2))
    read_rate = max(0.0, (dio.read_bytes - prev.get("read", dio.read_bytes)) / dt / (1024**2))
    write_rate = max(0.0, (dio.write_bytes - prev.get("write", dio.write_bytes)) / dt / (1024**2))

    prev = {"t": now, "swap_used": sw.used, "read": dio.read_bytes, "write": dio.write_bytes}
    row = {"gpu": gpu, "vm": vm, "sw": sw, "cpu": cpu, "comfy": comfy,
           "comfy_rss": comfy_rss, "comfy_vram": comfy_vram, "qr": qr, "qp": qp,
           "swap_rate": swap_rate, "read_rate": read_rate, "write_rate": write_rate}
    return row, prev


def csv_row(r):
    g = r["gpu"]
    return {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "gpu_util": g.get("util", ""), "vram_used_gb": round(g.get("vram_used", 0), 2),
        "vram_total_gb": round(g.get("vram_total", 0), 2), "gpu_temp": g.get("temp", ""),
        "gpu_power": g.get("power", ""), "cpu_pct": r["cpu"],
        "ram_used_gb": round(r["vm"].used / GB, 2), "ram_total_gb": round(r["vm"].total / GB, 2),
        "ram_pct": r["vm"].percent, "swap_used_gb": round(r["sw"].used / GB, 2),
        "swap_pct": r["sw"].percent, "swap_rate_mbs": round(r["swap_rate"], 1),
        "disk_read_mbs": round(r["read_rate"], 1), "disk_write_mbs": round(r["write_rate"], 1),
        "comfy_rss_gb": round(r["comfy_rss"], 2),
        "comfy_vram_gb": round(r["comfy_vram"], 2) if r["comfy_vram"] is not None else "",
        "q_running": r["qr"] if r["qr"] is not None else "", "q_pending": r["qp"] or "",
    }


def render(r):
    g = r["gpu"]
    lines = []
    lines.append(f"  ComfyUI monitor  -  {time.strftime('%H:%M:%S')}   (Ctrl+C to stop)")
    lines.append("  " + "-" * 58)
    if r["comfy"]:
        status = "RUNNING" if r["qr"] else "idle"
        q = f"  queue: {r['qr']} running / {r['qp']} pending" if r["qr"] is not None else "  (API unreachable)"
        lines.append(f"  ComfyUI  PID {r['comfy'].pid}   [{status}]{q}")
    else:
        lines.append("  ComfyUI  server process not found (not running?)")
    lines.append("")
    if g.get("ok"):
        vf = g["vram_used"] / g["vram_total"]
        lines.append(f"  GPU util  [{bar(g['util']/100)}] {g['util']:5.0f}%   "
                     f"{g['temp']:.0f}C  {g['power']:.0f}/{g['power_limit']:.0f}W")
        cv = f"   (ComfyUI {r['comfy_vram']:.1f} GB)" if r["comfy_vram"] is not None else ""
        lines.append(f"  VRAM      [{bar(vf)}] {g['vram_used']:5.1f}/{g['vram_total']:.0f} GB{cv}")
    else:
        lines.append("  GPU       nvidia-smi unavailable")
    vm, sw = r["vm"], r["sw"]
    lines.append(f"  CPU       [{bar(r['cpu']/100)}] {r['cpu']:5.0f}%")
    lines.append(f"  RAM       [{bar(vm.percent/100)}] {vm.percent:5.0f}%  "
                 f"{vm.used/GB:.1f}/{vm.total/GB:.0f} GB   (ComfyUI {r['comfy_rss']:.1f} GB)")
    lines.append(f"  Pagefile  [{bar(sw.percent/100)}] {sw.percent:5.0f}%  "
                 f"{sw.used/GB:.1f}/{sw.total/GB:.0f} GB   {r['swap_rate']:.0f} MB/s")
    lines.append(f"  Disk I/O  read {r['read_rate']:6.0f} MB/s   write {r['write_rate']:6.0f} MB/s")
    lines.append("")
    warns = diagnose(vm, sw, g, r["comfy_rss"], r["swap_rate"])
    if warns:
        for lvl, msg in warns:
            tag = "!!" if lvl == "CRIT" else " *"
            lines.append(f"  {tag} {msg}")
    else:
        lines.append("   . nothing alarming - resources have headroom.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Live resource monitor for ComfyUI.")
    ap.add_argument("--interval", type=float, default=2.0, help="refresh seconds (default 2)")
    ap.add_argument("--log", metavar="CSV", help="append readings to this CSV file")
    ap.add_argument("--once", action="store_true", help="print one snapshot and exit")
    args = ap.parse_args()

    writer = fh = None
    if args.log:
        new = not os.path.exists(args.log)
        fh = open(args.log, "a", newline="")
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if new:
            writer.writeheader()

    prev = {}
    psutil.cpu_percent(interval=None)  # prime the CPU counter
    try:
        while True:
            r, prev = snapshot(prev)
            if not args.once:
                os.system("cls" if os.name == "nt" else "clear")
            print(render(r))
            if writer:
                writer.writerow(csv_row(r)); fh.flush()
            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n  stopped.")
    finally:
        if fh:
            fh.close()


if __name__ == "__main__":
    main()
