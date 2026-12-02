#!/usr/bin/env python3
import time
import socket
import urllib.parse
import statistics
import json
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import matplotlib.pyplot as plt

PROXY_HOST = '127.0.0.1'
PROXY_PORT = 8888
TARGET_ORIGIN_URL = 'http://httpbin.org/get'
EXP1_CSV_FILE = 'exp1_results.csv'
EXP1_JSON_FILE = 'exp1_summary.json'
PLOT_LATENCY_BOXPLOT = 'exp1_cache_latency_boxplot.png'

EXP2_CSV_FILE = 'exp2_results.csv'
EXP2_JSON_FILE = 'exp2_summary.json'
PLOT_EXP2_CHART = 'exp2_concurrency_throughput.png'
CONCURRENCY_LEVELS = [1, 5, 10, 25, 50]
REQUESTS_PER_LEVEL = 50


def measure_single_request(url, use_proxy=True):
    parsed = urllib.parse.urlparse(url)
    host = PROXY_HOST if use_proxy else parsed.hostname
    port = PROXY_PORT if use_proxy else (parsed.port or 80)
    request_uri = url if use_proxy else (parsed.path or '/')

    raw_request = (
        f"GET {request_uri} HTTP/1.1\r\n"
        f"Host: {parsed.hostname}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode('utf-8')

    start_time = time.perf_counter()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        sock.connect((host, port))
        sock.sendall(raw_request)
        response_bytes = bytearray()
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            response_bytes.extend(chunk)
        sock.close()
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        first_line = response_bytes.split(b'\r\n')[0].decode('utf-8', errors='ignore')
        status_code = int(first_line.split()[1]) if len(first_line.split()) >= 2 else 0
        return elapsed_ms, status_code, bytes(response_bytes)
    except Exception:
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return elapsed_ms, 500, b""


def calculate_stats(latencies):
    if not latencies:
        return {'mean': 0.0, 'median': 0.0, 'std_dev': 0.0, 'p95': 0.0}
    sorted_lat = sorted(latencies)
    p95_idx = min(int(0.95 * len(sorted_lat)), len(sorted_lat) - 1)
    return {
        'mean': statistics.mean(sorted_lat),
        'median': statistics.median(sorted_lat),
        'std_dev': statistics.stdev(sorted_lat) if len(sorted_lat) > 1 else 0.0,
        'p95': sorted_lat[p95_idx]
    }


def run_experiment_1(target_url, num_trials=50):
    print("\n[+] Starting Experiment 1: Cache Tier Latency Analysis...")
    results = {'Direct': [], 'Cache_Miss': [], 'Fresh_Hit': [], 'Stale_Hit': []}

    print("  -> Benchmarking Direct Origin Requests...")
    for _ in range(num_trials):
        lat, status, _ = measure_single_request(target_url, use_proxy=False)
        if status == 200:
            results['Direct'].append(lat)
        time.sleep(0.05)

    print("  -> Benchmarking Proxy Cache Misses...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(f"{target_url}?trial={i}", use_proxy=True)
        if status == 200:
            results['Cache_Miss'].append(lat)
        time.sleep(0.05)

    print("  -> Benchmarking Proxy Fresh Cache Hits...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(f"{target_url}?trial={i}", use_proxy=True)
        if status == 200:
            results['Fresh_Hit'].append(lat)

    print("  -> Waiting 22 seconds for entries to become Stale...")
    time.sleep(22)

    print("  -> Benchmarking Proxy Stale Cache Hits...")
    for i in range(num_trials):
        lat, status, _ = measure_single_request(f"{target_url}?trial={i}", use_proxy=True)
        if status == 200:
            results['Stale_Hit'].append(lat)

    return results


def save_and_plot_exp1(exp1_data):
    summary = {}
    with open(EXP1_CSV_FILE, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['cache_state', 'trial', 'latency_ms'])
        for state, values in exp1_data.items():
            stats = calculate_stats(values)
            summary[state] = {
                'count': len(values),
                'mean_ms': round(stats['mean'], 3),
                'median_ms': round(stats['median'], 3),
                'p95_ms': round(stats['p95'], 3),
                'std_dev_ms': round(stats['std_dev'], 3),
            }
            print(
                f"  {state:10s} | n={len(values):2d} | "
                f"Mean={stats['mean']:7.2f} ms | Median={stats['median']:7.2f} ms | "
                f"P95={stats['p95']:7.2f} ms | StdDev={stats['std_dev']:6.2f} ms"
            )
            for idx, val in enumerate(values, start=1):
                writer.writerow([state, idx, round(val, 4)])

    with open(EXP1_JSON_FILE, 'w', encoding='utf-8') as jf:
        json.dump(summary, jf, indent=2)

    fig, ax = plt.subplots(figsize=(8, 5))
    labels = list(exp1_data.keys())
    ax.boxplot(
        [exp1_data[k] for k in labels],
        labels=labels,
        patch_artist=True,
        boxprops=dict(facecolor='#D9E1F2', color='#1F497D'),
        medianprops=dict(color='#C65911', linewidth=2)
    )
    ax.set_title('Experiment 1: Response Time Distribution Across Cache Tiers', fontweight='bold')
    ax.set_ylabel('End-to-End Latency (ms)')
    ax.grid(axis='y', linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.savefig(PLOT_LATENCY_BOXPLOT, dpi=200)


def run_experiment_2(target_url, concurrency_levels=CONCURRENCY_LEVELS, total_requests=REQUESTS_PER_LEVEL):
    print("\n[+] Starting Experiment 2: Concurrency & Throughput Analysis...")
    results_by_level = {}

    for workers in concurrency_levels:
        print(f"  -> Testing concurrency level: {workers} workers ({total_requests} requests)...")
        latencies = []
        status_codes = []
        raw_trials = []

        wall_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(measure_single_request, f"{target_url}?exp2_w={workers}&req={i}", True)
                for i in range(total_requests)
            ]
            for idx, fut in enumerate(as_completed(futures), start=1):
                lat_ms, code, _ = fut.result()
                status_codes.append(code)
                if code == 200:
                    latencies.append(lat_ms)
                raw_trials.append((workers, idx, lat_ms, code))
        elapsed_sec = max(time.perf_counter() - wall_start, 1e-6)

        ok_count = sum(1 for c in status_codes if c == 200)
        throughput_rps = ok_count / elapsed_sec
        stats = calculate_stats(latencies)

        results_by_level[workers] = {
            'workers': workers,
            'total_requests': total_requests,
            'success_count': ok_count,
            'error_count': total_requests - ok_count,
            'elapsed_sec': round(elapsed_sec, 4),
            'throughput_rps': round(throughput_rps, 2),
            'mean_ms': round(stats['mean'], 3),
            'median_ms': round(stats['median'], 3),
            'p95_ms': round(stats['p95'], 3),
            'std_dev_ms': round(stats['std_dev'], 3),
            'trials': raw_trials,
        }

        print(
            f"     Workers={workers:2d} | OK={ok_count:2d}/{total_requests:2d} | "
            f"Throughput={throughput_rps:6.2f} req/s | Mean={stats['mean']:7.2f} ms | "
            f"P95={stats['p95']:7.2f} ms"
        )

    return results_by_level


def save_and_plot_exp2(exp2_data):
    summary = {}
    with open(EXP2_CSV_FILE, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['workers', 'trial', 'latency_ms', 'status_code'])
        for workers, info in exp2_data.items():
            summary[str(workers)] = {
                k: v for k, v in info.items() if k != 'trials'
            }
            for w, trial_num, lat_ms, code in info['trials']:
                writer.writerow([w, trial_num, round(lat_ms, 4), code])

    with open(EXP2_JSON_FILE, 'w', encoding='utf-8') as jf:
        json.dump(summary, jf, indent=2)

    workers_list = list(exp2_data.keys())
    throughputs = [exp2_data[w]['throughput_rps'] for w in workers_list]
    mean_latencies = [exp2_data[w]['mean_ms'] for w in workers_list]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))

    ax1.plot(workers_list, throughputs, marker='o', linewidth=2, color='#1F497D')
    ax1.set_title('Throughput vs. Concurrency')
    ax1.set_xlabel('Concurrent Workers')
    ax1.set_ylabel('Throughput (requests/sec)')
    ax1.grid(True, linestyle='--', alpha=0.7)

    ax2.plot(workers_list, mean_latencies, marker='s', linewidth=2, color='#C65911')
    ax2.set_title('Mean Latency vs. Concurrency')
    ax2.set_xlabel('Concurrent Workers')
    ax2.set_ylabel('Mean Latency (ms)')
    ax2.grid(True, linestyle='--', alpha=0.7)

    plt.tight_layout()
    plt.savefig(PLOT_EXP2_CHART, dpi=200)


if __name__ == '__main__':
    exp1_res = run_experiment_1(TARGET_ORIGIN_URL, num_trials=50)
    save_and_plot_exp1(exp1_res)
    print("\n[✔] Experiment 1 Complete!")

    exp2_res = run_experiment_2(TARGET_ORIGIN_URL)
    save_and_plot_exp2(exp2_res)
    print("\n[✔] Experiment 2 Complete!")