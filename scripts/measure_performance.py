"""Measure OTA-Gate CLI, API, and UI performance across 5 repetitions and write docs/PERFORMANCE.md."""

from __future__ import annotations

import cProfile
import ctypes
import io
import json
import os
import platform
import pstats
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numba

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS_PATH = REPO_ROOT / "golden" / "corpus.npz"
DEFAULT_CACHE_DIR = REPO_ROOT / ".otagate_cache" / "engines"


@dataclass(frozen=True)
class BenchmarkRow:
    """Summary of 5 repetitions against target budget."""

    name: str
    goal_label: str
    goal_seconds: float
    unit: str
    samples_seconds: list[float]
    cprofile_top15: str | None = None

    @property
    def min_val(self) -> float:
        factor = 1000.0 if self.unit == "ms" else 1.0
        return min(self.samples_seconds) * factor

    @property
    def median_val(self) -> float:
        factor = 1000.0 if self.unit == "ms" else 1.0
        return statistics.median(self.samples_seconds) * factor

    @property
    def max_val(self) -> float:
        factor = 1000.0 if self.unit == "ms" else 1.0
        return max(self.samples_seconds) * factor

    @property
    def met_goal(self) -> bool:
        return statistics.median(self.samples_seconds) <= self.goal_seconds


def _cpu_description() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            winreg.CloseKey(key)
            return f"{str(name).strip()} ({os.cpu_count() or '?'} logical CPUs)"
        except OSError:
            pass
    return f"{platform.processor() or platform.machine()} ({os.cpu_count() or '?'} logical CPUs)"


def _ram_gib() -> str:
    if sys.platform == "win32":

        class _MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = _MemoryStatusEx()
        mem.dwLength = ctypes.sizeof(mem)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return f"{mem.ullTotalPhys / (1024**3):.1f} GiB"
    elif Path("/proc/meminfo").is_file():
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return f"{kb / (1024**2):.1f} GiB"
    elif sys.platform != "win32" and hasattr(os, "sysconf"):
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            phys_pages = os.sysconf("SC_PHYS_PAGES")
            if page_size > 0 and phys_pages > 0:
                return f"{(page_size * phys_pages) / (1024**3):.1f} GiB"
        except (OSError, ValueError):
            pass
    return "unknown"


def _run_gate_cli(head_ref: str, *, evidence_dir: Path, full: bool = False) -> float:
    cmd = [
        sys.executable,
        "-m",
        "otagate.cli",
        "gate",
        "--base",
        "baseline",
        "--head",
        head_ref,
        "--seed",
        "1",
        "--evidence-dir",
        str(evidence_dir),
        "--repo",
        str(REPO_ROOT),
        "--allow-dirty",
    ]
    if full:
        cmd.append("--full")

    env = dict(os.environ)
    src_dir = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = (
        f"{src_dir}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_dir
    )

    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd, cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=False
    )
    elapsed = time.perf_counter() - t0
    expected = 1 if "r11" in head_ref else 0
    if proc.returncode != expected:
        raise RuntimeError(
            f"Gate {head_ref} failed ({proc.returncode}): {proc.stdout}\n{proc.stderr}"
        )
    return elapsed


def _profile_gate_in_process(
    head_ref: str, *, full: bool, clear_cache: bool, evidence_dir: Path
) -> str:
    """Capture cProfile top 15 functions by cumulative time when a workload misses its target."""
    from otagate.corpus.corpus import Corpus
    from otagate.gate.config import GateConfig
    from otagate.gate.engine import Gate

    default_cfg = GateConfig.load_default(REPO_ROOT)
    cfg = GateConfig(
        blocks_yaml=default_cfg.blocks_yaml,
        impact_graph_yaml=default_cfg.impact_graph_yaml,
        tiers_yaml=default_cfg.tiers_yaml,
        oracle_yaml=default_cfg.oracle_yaml,
        cache_dir=default_cfg.cache_dir,
        evidence_dir=evidence_dir,
    )
    if clear_cache and cfg.cache_dir.exists():
        shutil.rmtree(cfg.cache_dir, ignore_errors=True)

    corpus = Corpus.load(CORPUS_PATH)
    gate_obj = Gate(repo=REPO_ROOT, corpus_path=CORPUS_PATH, cfg=cfg, corpus=corpus)

    prof = cProfile.Profile()
    prof.enable()
    for _ in gate_obj.run("baseline", head_ref, seed=1, full=full):
        pass
    prof.disable()

    buf = io.StringIO()
    pstats.Stats(prof, stream=buf).strip_dirs().sort_stats("cumtime").print_stats(15)
    return buf.getvalue().strip()


def _measure_api_and_ui(port: int, reps: int) -> tuple[list[float], list[float]]:
    """Start otagate serve on localhost and measure API TTFB and Playwright UI load."""
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("Node.js ('node') is required for Playwright UI timing.")

    otagate_cmd = [
        sys.executable,
        "-m",
        "otagate.cli",
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    env = dict(os.environ)
    src_dir = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = (
        f"{src_dir}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_dir
    )

    server_proc = subprocess.Popen(
        otagate_cmd,
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    api_times: list[float] = []
    ui_times: list[float] = []
    try:
        health_url = f"http://127.0.0.1:{port}/api/health"
        ready = False
        for _ in range(100):
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.25)
        if not ready:
            raise RuntimeError(f"Server did not respond on {health_url}")

        # Warm one health request so connection/state init is settled, then time 5 repetitions
        urllib.request.urlopen(health_url, timeout=2.0).close()
        for _ in range(reps):
            t0 = time.perf_counter()
            with urllib.request.urlopen(health_url, timeout=5.0) as resp:
                resp.read(1)
                first_byte_elapsed = time.perf_counter() - t0
                resp.read()
            api_times.append(first_byte_elapsed)

        # Measure UI load 5 times using Playwright installed under web/node_modules
        pw_script = f"""
const {{ chromium }} = require("./node_modules/playwright");
(async () => {{
  const browser = await chromium.launch({{ channel: "chrome", headless: true }});
  const times = [];
  for (let i = 0; i < {reps}; i++) {{
    const ctx = await browser.newContext({{ viewport: {{ width: 1280, height: 720 }} }});
    const page = await ctx.newPage();
    const t0 = performance.now();
    await page.goto("http://127.0.0.1:{port}/");
    await page.getByTestId("release-select").waitFor({{ state: "visible", timeout: 20000 }});
    times.push((performance.now() - t0) / 1000.0);
    await ctx.close();
  }}
  await browser.close();
  console.log(JSON.stringify(times));
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        pw_proc = subprocess.run(
            [node_bin, "-e", pw_script],
            cwd=str(REPO_ROOT / "web"),
            capture_output=True,
            text=True,
            check=True,
        )
        ui_times = [float(x) for x in json.loads(pw_proc.stdout.strip())]
    finally:
        server_proc.terminate()
        try:
            server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_proc.kill()

    return api_times, ui_times


def measure_all(reps: int = 5) -> list[BenchmarkRow]:
    """Run all performance benchmarks with the specified repetition count."""
    rows: list[BenchmarkRow] = []
    with tempfile.TemporaryDirectory(prefix="otagate-perf-") as tmp_str:
        tmp_dir = Path(tmp_str)

        # 1. r00 cold (empty numba/engine cache per run)
        r00_cold: list[float] = []
        for idx in range(reps):
            if DEFAULT_CACHE_DIR.exists():
                shutil.rmtree(DEFAULT_CACHE_DIR, ignore_errors=True)
            t = _run_gate_cli("release/r00-refactor", evidence_dir=tmp_dir / f"r00_cold_{idx}")
            r00_cold.append(t)
        cold_prof = (
            _profile_gate_in_process(
                "release/r00-refactor",
                full=False,
                clear_cache=True,
                evidence_dir=tmp_dir / "prof_r00_cold",
            )
            if statistics.median(r00_cold) > 10.0
            else None
        )
        rows.append(BenchmarkRow("r00 gate (cold cache)", "< 10 s", 10.0, "s", r00_cold, cold_prof))

        # 2. r00 warm (5 reps after cache is populated)
        r00_warm: list[float] = []
        for idx in range(reps):
            t = _run_gate_cli("release/r00-refactor", evidence_dir=tmp_dir / f"r00_warm_{idx}")
            r00_warm.append(t)
        warm_prof = (
            _profile_gate_in_process(
                "release/r00-refactor",
                full=False,
                clear_cache=False,
                evidence_dir=tmp_dir / "prof_r00_warm",
            )
            if statistics.median(r00_warm) > 5.0
            else None
        )
        rows.append(BenchmarkRow("r00 gate (warm cache)", "< 5 s", 5.0, "s", r00_warm, warm_prof))

        # 3. r11 warm without pacing (pre-warm once so r11 engine cache is populated)
        _run_gate_cli("release/r11-lowgrip-trigger-floor", evidence_dir=tmp_dir / "r11_prewarm")
        r11_warm: list[float] = []
        for idx in range(reps):
            t = _run_gate_cli(
                "release/r11-lowgrip-trigger-floor", evidence_dir=tmp_dir / f"r11_warm_{idx}"
            )
            r11_warm.append(t)
        r11_warm_prof = (
            _profile_gate_in_process(
                "release/r11-lowgrip-trigger-floor",
                full=False,
                clear_cache=False,
                evidence_dir=tmp_dir / "prof_r11_warm",
            )
            if statistics.median(r11_warm) > 10.0
            else None
        )
        rows.append(
            BenchmarkRow(
                "r11 gate warm (stops run 39)", "< 10 s", 10.0, "s", r11_warm, r11_warm_prof
            )
        )

        # 4. r11 with --full (500 runs)
        r11_full: list[float] = []
        for idx in range(reps):
            t = _run_gate_cli(
                "release/r11-lowgrip-trigger-floor",
                evidence_dir=tmp_dir / f"r11_full_{idx}",
                full=True,
            )
            r11_full.append(t)
        r11_full_prof = (
            _profile_gate_in_process(
                "release/r11-lowgrip-trigger-floor",
                full=True,
                clear_cache=False,
                evidence_dir=tmp_dir / "prof_r11_full",
            )
            if statistics.median(r11_full) > 60.0
            else None
        )
        rows.append(
            BenchmarkRow("r11 gate --full (500 runs)", "< 60 s", 60.0, "s", r11_full, r11_full_prof)
        )

        # 5 & 6. API TTFB and Playwright UI load
        api_times, ui_times = _measure_api_and_ui(port=8177, reps=reps)
        rows.append(
            BenchmarkRow("API first byte (/api/health)", "< 200 ms", 0.200, "ms", api_times)
        )
        rows.append(BenchmarkRow("UI load (Playwright /)", "< 2 s", 2.0, "s", ui_times))

    return rows


def render_markdown(rows: list[BenchmarkRow], reps: int) -> str:
    """Format machine specification, measured benchmark table, and any cProfile hotspots."""
    lines = [
        "# OTA-Gate Measured Performance Report",
        "",
        "Measured with `scripts/measure_performance.py` without tuning thresholds, budgets, or engine code.",
        "",
        "## Test Machine",
        "",
        f"- **CPU:** {_cpu_description()}",
        f"- **RAM:** {_ram_gib()}",
        f"- **OS:** {platform.platform()}",
        f"- **Python:** {sys.version.split()[0]}",
        f"- **Numba:** {numba.__version__}",
        f"- **Repetitions per benchmark:** `{reps}`",
        "",
        "## Benchmark Results",
        "",
        "| Workload | Goal | Min | Median | Max | Unit | Status |",
        "|---|---|---|---|---|---|---|",
    ]

    for row in rows:
        fmt = "{:.1f}" if row.unit == "ms" else "{:.2f}"
        status = "PASS" if row.met_goal else "**MISSED**"
        lines.append(
            f"| {row.name} | {row.goal_label} | {fmt.format(row.min_val)} | "
            f"{fmt.format(row.median_val)} | {fmt.format(row.max_val)} | {row.unit} | {status} |"
        )

    missed = [r for r in rows if not r.met_goal]
    lines.append("")
    if not missed:
        lines.append("All measured medians met their configured performance goals.")
    else:
        lines.append("## Missed Goal Profiles (`cProfile` Top 15 by Cumulative Time)")
        lines.append("")
        for r in missed:
            lines.append(
                f"### {r.name} (median {r.median_val:.2f} {r.unit} vs goal {r.goal_label})"
            )
            lines.append("")
            if r.cprofile_top15:
                lines.append("```text")
                lines.append(r.cprofile_top15)
                lines.append("```")
            else:
                lines.append(
                    "_Subprocess client/server timing missed goal (no in-process gate profile)._"
                )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    out_path = REPO_ROOT / "docs" / "PERFORMANCE.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = measure_all(reps=5)
    md = render_markdown(rows, reps=5)
    out_path.write_text(md, encoding="utf-8")
    print(f"Wrote performance report -> {out_path}")
    for row in rows:
        unit = row.unit
        print(
            f"  {row.name:<30} min={row.min_val:.2f}{unit} med={row.median_val:.2f}{unit} "
            f"max={row.max_val:.2f}{unit} goal={row.goal_label} -> "
            f"{'PASS' if row.met_goal else 'MISSED'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
