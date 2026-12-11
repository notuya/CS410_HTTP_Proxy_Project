#!/usr/bin/env python3
"""
CS 410: Data Communications & Networks
Complete HTTP Proxy Empirical Benchmarking Suite (Experiments 1–4)

Authors: Odinichi Otuya & Jaiden Wolete

Usage:

1. Start proxy_server.py in Terminal 1:
python3 proxy_server.py

2. Run all four experiments in Terminal 2:
python3 benchmark_suite.py

3.Or run a specific experiment:

python3 benchmark_suite.py --exp 1
python3 benchmark_suite.py --exp 2
python3 benchmark_suite.py --exp 3
python3 benchmark_suite.py --exp 4
"""

import argparse
import csv
import hashlib
import hmac
import json
import socket
import statistics
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import matplotlib.pyplot as plt


# ==============================================================================
# SHARED CONFIGURATION
# ==============================================================================

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8888

# Experiment 1 & 2 Settings
TARGET_ORIGIN_URL = "http://httpbin.org/get"
EXP1_TRIALS = 50
EXP1_STALE_WAIT_SEC = 22
EXP1_CSV_FILE = "exp1_results.csv"
EXP1_JSON_FILE = "exp1_summary.json"
EXP1_PLOT_FILE = "exp1_cache_latency_boxplot.png"

EXP2_CONCURRENCY_LEVELS = [1, 5, 10, 25, 50, 100]
EXP2_REQUESTS_PER_LEVEL = 50
EXP2_CSV_FILE = "exp2_results.csv"
EXP2_JSON_FILE = "exp2_summary.json"
EXP2_PLOT_FILE = "exp2_concurrency_throughput.png"

# Experiment 3 Settings
EXP3_ORIGIN_HOST = "127.0.0.1"
EXP3_ORIGIN_PORT = 8000
SECRET_KEY = b"cs410-benchmark-secret"
EXP3_PAYLOAD_SIZES = [1024, 102400]  # 1 KB and 100 KB
EXP3_HASH_TRIALS = 1000
EXP3_REQUEST_TRIALS = 100
EXP3_CSV_FILE = "experiment3_results.csv"
EXP3_OVERHEAD_PLOT = "experiment3_overhead.png"
EXP3_PERF_PLOT = "experiment3_performance.png"

# Experiment 4 Settings
EXP4_BLACKLIST_SIZES = [10, 100, 1000, 10000, 50000, 100000]
EXP4_TRIALS = 30
EXP4_CSV_FILE = "experiment4_results.csv"
EXP4_COMPLEXITY_PLOT = "experiment4_complexity.png"
EXP4_PROXY_PLOT = "experiment4_proxy_performance.png"


# ==============================================================================
# HELPER FUNCTIONS
# ==============================================================================

def check_proxy_reachable(host=PROXY_HOST, port=PROXY_PORT, timeout=3.0):
    """Verifies that the local proxy server is listening before running tests."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def calculate_stats(latencies):
    """Computes mean, median, std_dev, and 95th percentile latency in ms."""
    if not latencies:
        return {"mean": 0.0, "median": 0.0, "std_dev": 0.0, "p95": 0.0}
    sorted_lat = sorted(latencies)
    p95_idx = min(int(0.95 * len(sorted_lat)), len(sorted_lat) - 1)
    return {
        "mean": statistics.mean(sorted_lat),
        "median": statistics.median(sorted_lat),
        "std_dev": statistics.stdev(sorted_lat) if len(sorted_lat) > 1 else 0.0,
        "p95": sorted_lat[p95_idx],
    }


def measure_single_request(url, use_proxy=True, timeout=10.0):
    """Sends a raw HTTP/1.1 GET request and returns (elapsed_ms, status_code, body)."""
    parsed = urllib.parse.urlparse(url)
    host = PROXY_HOST if use_proxy else parsed.hostname
    port = PROXY_PORT if use_proxy else (parsed.port or 80)

    if use_proxy:
        request_uri = url
    else:
        request_uri = parsed.path or "/"
        if parsed.query:
            request_uri += f"?{parsed.query}"

    raw_request = (
        f"GET {request_uri} HTTP/1.1\r\n"
        f"Host: {parsed.hostname}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode("utf-8")

    start_time = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(raw_request)
            response_bytes = bytearray()
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                response_bytes.extend(chunk)
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        first_line = response_bytes.split(b"\r\n", 1)[0].decode("utf-8", errors="ignore")
        parts = first_line.split()
        status_code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        return elapsed_ms, status_code, bytes(response_bytes)
    except Exception:
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return elapsed_ms, 500, b""


# ==============================================================================
# EXPERIMENT 1: CACHE TIER LATENCY ANALYSIS
# ==============================================================================

def run_experiment_1(target_url=TARGET_ORIGIN_URL, num_trials=EXP1_TRIALS):
    print("\n" + "=" * 75)
    print("EXPERIMENT 1: CACHE TIER LATENCY ANALYSIS")
    print("=" * 75)

    if not check_proxy_reachable():
        raise RuntimeError(
            f"Proxy not reachable at {PROXY_HOST}:{PROXY_PORT}. "
            "Start proxy_server.py in another terminal first."
        )

    results = {"Direct": [], "Cache_Miss": [], "Fresh_Hit": [], "Stale_Hit": []}
    run_id = int(time.time())

    print("  -> Benchmarking Direct Origin Requests...")
    for _ in range(num_trials):
        lat, status, _ = measure_single_request(target_url, use_proxy=False)
        if status == 200:
            results["Direct"].append(lat)
        time.sleep(0.05)

    print("  -> Benchmarking Proxy Cache Misses...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(
            f"{target_url}?run={run_id}&trial={i}", use_proxy=True
        )
        if status == 200:
            results["Cache_Miss"].append(lat)
        time.sleep(0.05)

    print("  -> Benchmarking Proxy Fresh Cache Hits (< 20s TTL)...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(
            f"{target_url}?run={run_id}&trial={i}", use_proxy=True
        )
        if status == 200:
            results["Fresh_Hit"].append(lat)

    print(f"  -> Waiting {EXP1_STALE_WAIT_SEC} seconds for cached entries to become Stale...")
    time.sleep(EXP1_STALE_WAIT_SEC)

    print("  -> Benchmarking Proxy Stale Cache Hits (20s-40s TTL)...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(
            f"{target_url}?run={run_id}&trial={i}", use_proxy=True
        )
        if status == 200:
            results["Stale_Hit"].append(lat)

    summary = {}
    with open(EXP1_CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["cache_state", "trial", "latency_ms"])
        for state, values in results.items():
            stats = calculate_stats(values)
            summary[state] = {
                "count": len(values),
                "mean_ms": round(stats["mean"], 3),
                "median_ms": round(stats["median"], 3),
                "p95_ms": round(stats["p95"], 3),
                "std_dev_ms": round(stats["std_dev"], 3),
            }
            print(
                f"  {state:10s} | n={len(values):2d} | "
                f"Mean={stats['mean']:7.2f} ms | Median={stats['median']:7.2f} ms | "
                f"P95={stats['p95']:7.2f} ms | StdDev={stats['std_dev']:6.2f} ms"
            )
            for idx, val in enumerate(values, start=1):
                writer.writerow([state, idx, round(val, 4)])

    with open(EXP1_JSON_FILE, "w", encoding="utf-8") as jf:
        json.dump(summary, jf, indent=2)

    fig, ax = plt.subplots(figsize=(8, 5))
    labels = list(results.keys())
    ax.boxplot(
        [results[k] for k in labels],
        labels=labels,
        patch_artist=True,
        boxprops=dict(facecolor="#D9E1F2", color="#1F497D"),
        medianprops=dict(color="#C65911", linewidth=2),
    )
    ax.set_title("Experiment 1: Response Time Distribution Across Cache Tiers", fontweight="bold")
    ax.set_ylabel("End-to-End Latency (ms)")
    ax.grid(axis="y", linestyle="--", alpha=0.7)
    plt.tight_layout()
    plt.savefig(EXP1_PLOT_FILE, dpi=200)
    plt.close()

    print(f"[OK] Saved {EXP1_CSV_FILE}, {EXP1_JSON_FILE}, and {EXP1_PLOT_FILE}")
    return summary


# ==============================================================================
# EXPERIMENT 2: CONCURRENCY & THROUGHPUT SCALING
# ==============================================================================

def run_experiment_2(
    target_url=TARGET_ORIGIN_URL,
    concurrency_levels=EXP2_CONCURRENCY_LEVELS,
    total_requests=EXP2_REQUESTS_PER_LEVEL,
):
    print("\n" + "=" * 75)
    print("EXPERIMENT 2: CONCURRENCY & THROUGHPUT ANALYSIS")
    print("=" * 75)

    if not check_proxy_reachable():
        raise RuntimeError(
            f"Proxy not reachable at {PROXY_HOST}:{PROXY_PORT}. "
            "Start proxy_server.py in another terminal first."
        )

    results_by_level = {}
    run_id = int(time.time())

    for workers in concurrency_levels:
        print(f"  -> Testing concurrency level: {workers} workers ({total_requests} requests)...")
        latencies = []
        raw_trials = []
        ok_count = 0

        wall_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(
                    measure_single_request,
                    f"{target_url}?exp2_run={run_id}&w={workers}&req={i % 5}",
                    True,
                )
                for i in range(total_requests)
            ]
            for idx, fut in enumerate(as_completed(futures), start=1):
                lat_ms, code, _ = fut.result()
                if code == 200:
                    ok_count += 1
                    latencies.append(lat_ms)
                raw_trials.append((workers, idx, lat_ms, code))
        elapsed_sec = max(time.perf_counter() - wall_start, 1e-6)

        throughput_rps = ok_count / elapsed_sec
        stats = calculate_stats(latencies)

        results_by_level[workers] = {
            "workers": workers,
            "total_requests": total_requests,
            "success_count": ok_count,
            "error_count": total_requests - ok_count,
            "elapsed_sec": round(elapsed_sec, 4),
            "throughput_rps": round(throughput_rps, 2),
            "mean_ms": round(stats["mean"], 3),
            "median_ms": round(stats["median"], 3),
            "p95_ms": round(stats["p95"], 3),
            "std_dev_ms": round(stats["std_dev"], 3),
            "trials": raw_trials,
        }

        print(
            f"     Workers={workers:3d} | OK={ok_count:2d}/{total_requests:2d} | "
            f"Throughput={throughput_rps:6.2f} req/s | Mean={stats['mean']:7.2f} ms | "
            f"P95={stats['p95']:7.2f} ms"
        )

    summary = {}
    with open(EXP2_CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["workers", "trial", "latency_ms", "status_code"])
        for workers, info in results_by_level.items():
            summary[str(workers)] = {k: v for k, v in info.items() if k != "trials"}
            for w, trial_num, lat_ms, code in info["trials"]:
                writer.writerow([w, trial_num, round(lat_ms, 4), code])

    with open(EXP2_JSON_FILE, "w", encoding="utf-8") as jf:
        json.dump(summary, jf, indent=2)

    workers_list = list(results_by_level.keys())
    throughputs = [results_by_level[w]["throughput_rps"] for w in workers_list]
    mean_latencies = [results_by_level[w]["mean_ms"] for w in workers_list]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    ax1.plot(workers_list, throughputs, marker="o", linewidth=2, color="#1F497D")
    ax1.set_title("Throughput vs. Concurrency")
    ax1.set_xlabel("Concurrent Workers")
    ax1.set_ylabel("Throughput (requests/sec)")
    ax1.grid(True, linestyle="--", alpha=0.7)

    ax2.plot(workers_list, mean_latencies, marker="s", linewidth=2, color="#C65911")
    ax2.set_title("Mean Latency vs. Concurrency")
    ax2.set_xlabel("Concurrent Workers")
    ax2.set_ylabel("Mean Latency (ms)")
    ax2.grid(True, linestyle="--", alpha=0.7)

    plt.tight_layout()
    plt.savefig(EXP2_PLOT_FILE, dpi=200)
    plt.close()

    print(f"[OK] Saved {EXP2_CSV_FILE}, {EXP2_JSON_FILE}, and {EXP2_PLOT_FILE}")
    return summary


# ==============================================================================
# EXPERIMENT 3: HTTP HEADER OVERHEAD & HMAC-SHA256 LATENCY
# ==============================================================================

def create_html_payload(size):
    html_start = (
        b"<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        b"<title>Proxy Benchmark</title></head><body>"
        b"<h1>HTTP Proxy Benchmark</h1><p>"
    )
    html_end = b"</p></body></html>"
    filler_size = size - len(html_start) - len(html_end)
    if filler_size < 0:
        raise ValueError("Payload size is too small.")
    return html_start + (b"A" * filler_size) + html_end


class LocalEchoOriginHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            remaining = content_length
            chunks = []
            while remaining > 0:
                data = self.rfile.read(min(65536, remaining))
                if not data:
                    break
                chunks.append(data)
                remaining -= len(data)
            html_body = b"".join(chunks)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(html_body)
            self.wfile.flush()
            self.close_connection = True
        except (BrokenPipeError, ConnectionResetError, OSError):
            self.close_connection = True

    def log_message(self, format, *args):
        pass


def start_local_origin_server():
    server = ThreadingHTTPServer((EXP3_ORIGIN_HOST, EXP3_ORIGIN_PORT), LocalEchoOriginHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.2)
    return server


def generate_hmac(payload):
    return hmac.new(SECRET_KEY, payload, hashlib.sha256).hexdigest()


def create_post_headers(payload_size, digest=None):
    headers = [
        f"POST http://{EXP3_ORIGIN_HOST}:{EXP3_ORIGIN_PORT}/ HTTP/1.1",
        f"Host: {EXP3_ORIGIN_HOST}:{EXP3_ORIGIN_PORT}",
        "Content-Type: text/html",
        f"Content-Length: {payload_size}",
        "Connection: close",
    ]
    if digest is not None:
        headers.append(f"X-Proxy-Auth: {digest}")
    return ("\r\n".join(headers) + "\r\n\r\n").encode("iso-8859-1")



def send_exp3_proxy_request(payload, headers, expected_size, max_retries=6):
    request = headers + payload
    last_err = None

    for attempt in range(max_retries):
        try:
            with socket.create_connection(
                (PROXY_HOST, PROXY_PORT), timeout=5.0
            ) as sock:

                sock.settimeout(10.0)
                sock.sendall(request)

                # Read response headers.
                response = bytearray()

                while b"\r\n\r\n" not in response:
                    chunk = sock.recv(4096)

                    if not chunk:
                        raise RuntimeError(
                            "Connection closed before response headers arrived."
                        )

                    response.extend(chunk)

                header_bytes, body_part = bytes(response).split(
                    b"\r\n\r\n", 1
                )

                # Check the HTTP response status.
                status_line = header_bytes.split(b"\r\n", 1)[0]

                if b" 200 " not in status_line:
                    raise RuntimeError(
                        f"Unexpected proxy response: {status_line!r}"
                    )

                # Find the response Content-Length.
                target_len = None

                for line in header_bytes.split(b"\r\n"):
                    if line.lower().startswith(b"content-length:"):
                        target_len = int(
                            line.split(b":", 1)[1].strip()
                        )
                        break

                if target_len is None:
                    raise RuntimeError(
                        "Response is missing Content-Length."
                    )

                body = bytearray(body_part)

                # Read until the complete response body arrives.
                while len(body) < target_len:
                    chunk = sock.recv(
                        min(4096, target_len - len(body))
                    )

                    if not chunk:
                        raise RuntimeError(
                            f"Incomplete response: "
                            f"expected {target_len}, got {len(body)}."
                        )

                    body.extend(chunk)

                if len(body) != expected_size:
                    raise RuntimeError(
                        f"Expected {expected_size} bytes, "
                        f"got {len(body)} bytes."
                    )

                return

        except (ConnectionResetError, BrokenPipeError,
                OSError, RuntimeError, ValueError) as exc:

            last_err = exc
            print(
                f"[EXP3 RETRY] Attempt {attempt + 1}/{max_retries}: {exc}",
                flush=True
            )

            time.sleep(0.15 * (attempt + 1))

    raise RuntimeError(
        f"Proxy request failed after {max_retries} attempts: {last_err}"
    ) from last_err



def run_experiment_3():
    print("\n" + "=" * 75)
    print("EXPERIMENT 3: HTTP HEADER OVERHEAD & HMAC-SHA256 LATENCY")
    print("=" * 75)

    if not check_proxy_reachable():
        raise RuntimeError(
            f"Proxy not reachable at {PROXY_HOST}:{PROXY_PORT}. "
            "Start proxy_server.py in another terminal first."
        )

    origin_server = start_local_origin_server()
    results = []

    try:
        for size in EXP3_PAYLOAD_SIZES:
            label = "SMALL 1 KB HTML PAYLOAD" if size == 1024 else "LARGE 100 KB HTML RESPONSE"
            payload = create_html_payload(size)
            digest = generate_hmac(payload)

            orig_headers = create_post_headers(size)
            auth_headers = create_post_headers(size, digest)
            extra_bytes = len(auth_headers) - len(orig_headers)
            overhead_pct = (extra_bytes / size) * 100.0

            hash_times = []
            for _ in range(EXP3_HASH_TRIALS):
                t0 = time.perf_counter_ns()
                generate_hmac(payload)
                hash_times.append((time.perf_counter_ns() - t0) / 1_000_000.0)
            avg_hash_ms = statistics.mean(hash_times)

            req_times = []
            for _ in range(EXP3_REQUEST_TRIALS):
                t0 = time.perf_counter()
                send_exp3_proxy_request(payload, auth_headers, size)
                req_times.append((time.perf_counter() - t0) * 1000.0)
                if size >= 102400:
                    time.sleep(0.01)
            avg_proxy_ms = statistics.mean(req_times)

            results.append({
                "Payload Type": label,
                "Payload Size (bytes)": size,
                "Original Header Bytes": len(orig_headers),
                "Authenticated Header Bytes": len(auth_headers),
                "Extra Header Bytes": extra_bytes,
                "Bandwidth Overhead (%)": round(overhead_pct, 4),
                "Average Hash Time (ms)": round(avg_hash_ms, 6),
                "Average Proxy Request Time (ms)": round(avg_proxy_ms, 6),
            })

            print(
                f"  {label:26s} | Extra={extra_bytes} B | Overhead={overhead_pct:7.4f}% | "
                f"Hash={avg_hash_ms:.6f} ms | Proxy={avg_proxy_ms:.6f} ms"
            )

        with open(EXP3_CSV_FILE, "w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)

        labels = ["1 KB HTML", "100 KB HTML"]
        overheads = [r["Bandwidth Overhead (%)"] for r in results]
        hash_times_plot = [r["Average Hash Time (ms)"] for r in results]
        proxy_times_plot = [r["Average Proxy Request Time (ms)"] for r in results]

        plt.figure(figsize=(8, 5))
        bars = plt.bar(labels, overheads, color="#1F497D")
        plt.title("HTTP Authentication Bandwidth Overhead")
        plt.xlabel("HTML Payload Size")
        plt.ylabel("Bandwidth Overhead (%)")
        plt.grid(axis="y", linestyle="--", alpha=0.4)
        for bar, val in zip(bars, overheads):
            plt.annotate(
                f"{val:.4f}%",
                (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                ha="center",
                va="bottom",
                xytext=(0, 5),
                textcoords="offset points",
            )
        plt.tight_layout()
        plt.savefig(EXP3_OVERHEAD_PLOT, dpi=200)
        plt.close()

        plt.figure(figsize=(8, 5))
        x_pos = range(len(labels))
        width = 0.35
        plt.bar([x - width / 2 for x in x_pos], hash_times_plot, width, label="Average Hash Time")
        plt.bar([x + width / 2 for x in x_pos], proxy_times_plot, width, label="Average Proxy Request Time")
        plt.xticks(list(x_pos), labels)
        plt.title("Authentication and Proxy Performance")
        plt.xlabel("HTML Payload Size")
        plt.ylabel("Time (milliseconds)")
        plt.legend()
        plt.grid(axis="y", linestyle="--", alpha=0.4)
        plt.tight_layout()
        plt.savefig(EXP3_PERF_PLOT, dpi=200)
        plt.close()

        print(f"[OK] Saved {EXP3_CSV_FILE}, {EXP3_OVERHEAD_PLOT}, and {EXP3_PERF_PLOT}")
        return results
    finally:
        origin_server.shutdown()
        origin_server.server_close()


# ==============================================================================
# EXPERIMENT 4: KEYWORD FILTER COMPLEXITY BENCHMARK
# ==============================================================================

def build_blacklist(size):
    return [f"blocked{i:06d}.example" for i in range(size)]


def benchmark_lookup(search_fn, target, repetitions, trials=EXP4_TRIALS):
    times = []
    for _ in range(trials):
        t0 = time.perf_counter_ns()
        for _ in range(repetitions):
            search_fn(target)
        elapsed_ns = time.perf_counter_ns() - t0
        times.append((elapsed_ns / repetitions) / 1_000_000.0)
    return statistics.mean(times), statistics.median(times)


def send_exp4_proxy_check(domain):
    digest = hmac.new(SECRET_KEY, b"", hashlib.sha256).hexdigest()
    request = (
        f"GET http://{domain}/ HTTP/1.1\r\n"
        f"Host: {domain}\r\n"
        f"X-Proxy-Auth: {digest}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")

    t0 = time.perf_counter_ns()
    with socket.create_connection((PROXY_HOST, PROXY_PORT), timeout=5.0) as client:
        client.settimeout(5.0)
        client.sendall(request)
        response = b""
        while b"\r\n" not in response:
            chunk = client.recv(4096)
            if not chunk:
                break
            response += chunk
    elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
    status_line = response.split(b"\r\n", 1)[0].decode("iso-8859-1", errors="replace")
    return status_line, elapsed_ms


def run_experiment_4():
    print("\n" + "=" * 75)
    print("EXPERIMENT 4: KEYWORD FILTER COMPLEXITY BENCHMARK")
    print("=" * 75)

    results = []
    for size in EXP4_BLACKLIST_SIZES:
        blacklist_list = build_blacklist(size)
        blacklist_set = set(blacklist_list)
        target = blacklist_list[-1]
        repetitions = max(20, min(2000, 200000 // size))

        list_avg, list_median = benchmark_lookup(lambda d: d in blacklist_list, target, repetitions)
        set_avg, set_median = benchmark_lookup(lambda d: d in blacklist_set, target, repetitions)
        speedup = (list_avg / set_avg) if set_avg > 0 else 0.0

        proxy_status = "Not tested"
        proxy_avg = None
        if size == 100000 and check_proxy_reachable():
            proxy_times = []
            for _ in range(5):
                try:
                    status, elapsed = send_exp4_proxy_check(target)
                    proxy_status = status
                    proxy_times.append(elapsed)
                except OSError as err:
                    proxy_status = f"Proxy error: {err}"
                    break
            if proxy_times:
                proxy_avg = statistics.mean(proxy_times)

        print(
            f"  Size={size:7,d} | O(N)={list_avg:.6f} ms | O(1)={set_avg:.6f} ms | "
            f"Speedup={speedup:8.2f}x"
        )

        results.append({
            "blacklist_size": size,
            "target_position": "last",
            "lookups_per_trial": repetitions,
            "trials": EXP4_TRIALS,
            "linear_average_ms": round(list_avg, 9),
            "linear_median_ms": round(list_median, 9),
            "hash_set_average_ms": round(set_avg, 9),
            "hash_set_median_ms": round(set_median, 9),
            "hash_set_speedup": round(speedup, 2),
            "proxy_status": proxy_status,
            "proxy_average_ms": round(proxy_avg, 6) if proxy_avg is not None else None,
        })

    with open(EXP4_CSV_FILE, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)

    sizes = [r["blacklist_size"] for r in results]
    linear_times = [r["linear_average_ms"] for r in results]
    hash_times = [r["hash_set_average_ms"] for r in results]

    plt.figure(figsize=(10, 6))
    plt.plot(sizes, linear_times, marker="o", linewidth=2, label="Linear Search O(N)")
    plt.plot(sizes, hash_times, marker="s", linewidth=2, label="Hash Set O(1) Average")
    plt.title("Experiment 4: Blacklist Lookup Complexity")
    plt.xlabel("Number of Blacklisted Domains")
    plt.ylabel("Average Lookup Time (milliseconds)")
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()
    plt.savefig(EXP4_COMPLEXITY_PLOT, dpi=200)
    plt.close()

    proxy_rows = [r for r in results if r["proxy_average_ms"] is not None]
    if proxy_rows:
        plt.figure(figsize=(8, 5))
        plt.bar([str(r["blacklist_size"]) for r in proxy_rows], [r["proxy_average_ms"] for r in proxy_rows])
        plt.title("Experiment 4: Integrated Proxy Filtering")
        plt.xlabel("Blacklist Size")
        plt.ylabel("Average Proxy Response Time (milliseconds)")
        plt.tight_layout()
        plt.savefig(EXP4_PROXY_PLOT, dpi=200)
        plt.close()

    print(f"[OK] Saved {EXP4_CSV_FILE}, {EXP4_COMPLEXITY_PLOT}, and {EXP4_PROXY_PLOT}")
    return results


# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="CS 410 HTTP Proxy Empirical Benchmarking Suite (Experiments 1-4)"
    )
    parser.add_argument(
        "--exp",
        type=int,
        choices=[1, 2, 3, 4],
        help="Run only one experiment (1, 2, 3, or 4). Runs all if omitted.",
    )
    args = parser.parse_args()

    if args.exp is None or args.exp == 1:
        run_experiment_1()
    if args.exp is None or args.exp == 2:
        run_experiment_2()
    if args.exp is None or args.exp == 3:
        run_experiment_3()
    if args.exp is None or args.exp == 4:
        run_experiment_4()

    print("\n[✔] Benchmarking suite finished.")


if __name__ == "__main__":
    main()