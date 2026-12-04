
#!/usr/bin/env python3

"""
CS410: Computer Networks
Experiment 4: Filter Complexity Benchmark

Compares:
1. Linear list search: O(N)
2. Hash set lookup: O(1) average
3. Integrated proxy blacklist filtering

Tests blacklist sizes up to 100,000 domains.
"""

import csv
import hmac
import hashlib
import socket
import statistics
import time
import matplotlib.pyplot as plt


# ---------- CONFIGURATION ----------

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8888

SECRET_KEY = b"cs410-benchmark-secret"

BLACKLIST_SIZES = [
    100,
    1000,
    10000,
    50000,
    100000
]

TRIALS = 30

OUTPUT_CSV = "experiment4_results.csv"
OUTPUT_GRAPH = "experiment4_complexity.png"
OUTPUT_PROXY_GRAPH = "experiment4_proxy_performance.png"


# ---------- GENERATE BLACKLIST DATA ----------

def build_blacklist(size):
    """Generate synthetic blacklist domains."""

    domains = [
        f"blocked{i:06d}.example"
        for i in range(size)
    ]

    return domains


# ---------- LOOKUP BENCHMARK ----------

def benchmark_lookup(search_function, target, repetitions):
    """Measure average and median lookup time."""

    lookup_times = []

    for _ in range(TRIALS):

        start = time.perf_counter_ns()

        for _ in range(repetitions):
            search_function(target)

        end = time.perf_counter_ns()

        elapsed = end - start

        average_time = (
            elapsed / repetitions
        ) / 1_000_000

        lookup_times.append(average_time)

    return (
        statistics.mean(lookup_times),
        statistics.median(lookup_times)
    )


def lookups_per_trial(size):
    """Adjust repetitions for each blacklist size."""

    return max(20, min(2000, 200000 // size))


# ---------- PROXY REQUEST BENCHMARK ----------

def send_proxy_request(domain):
    """
    Send an authenticated HTTP request through the proxy.
    Returns the HTTP response status and elapsed time.
    """

    body = b""

    digest = hmac.new(
        SECRET_KEY,
        body,
        hashlib.sha256
    ).hexdigest()

    request = (
        f"GET http://{domain}/ HTTP/1.1\r\n"
        f"Host: {domain}\r\n"
        f"X-Proxy-Auth: {digest}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("ascii")

    start = time.perf_counter_ns()

    with socket.create_connection(
        (PROXY_HOST, PROXY_PORT),
        timeout=5
    ) as client:

        client.settimeout(5)

        client.sendall(request)

        response = b""

        while b"\r\n" not in response:
            chunk = client.recv(4096)

            if not chunk:
                break

            response += chunk

    end = time.perf_counter_ns()

    elapsed_ms = (end - start) / 1_000_000

    status_line = response.split(b"\r\n", 1)[0]

    return status_line.decode(
        "iso-8859-1",
        errors="replace"
    ), elapsed_ms


# ---------- RUN EXPERIMENT ----------

def run_experiment():

    results = []

    print("=" * 75)
    print("EXPERIMENT 4: FILTER COMPLEXITY BENCHMARK")
    print("=" * 75)

    print("Comparing O(N) list search against O(1) average set lookup.")
    print()

    for size in BLACKLIST_SIZES:

        print("-" * 75)
        print(f"BLACKLIST SIZE: {size:,} DOMAINS")

        blacklist_list = build_blacklist(size)

        blacklist_set = set(blacklist_list)

        # Place target at the end of the list.
        # This measures worst-case successful list lookup.
        target = blacklist_list[-1]

        repetitions = lookups_per_trial(size)

        # Linear search
        list_avg, list_median = benchmark_lookup(
            lambda domain: domain in blacklist_list,
            target,
            repetitions
        )

        # Hash set lookup
        set_avg, set_median = benchmark_lookup(
            lambda domain: domain in blacklist_set,
            target,
            repetitions
        )

        # Calculate speedup
        speedup = (
            list_avg / set_avg
            if set_avg > 0
            else 0
        )

        print(f"Target domain: {target}")
        print(f"Lookups per trial: {repetitions:,}")

        print(f"Linear Search Average: {list_avg:.9f} ms")
        print(f"Linear Search Median:  {list_median:.9f} ms")

        print(f"Hash Set Average:      {set_avg:.9f} ms")
        print(f"Hash Set Median:       {set_median:.9f} ms")

        print(f"Hash Set Speedup:      {speedup:.2f}x")

        # Integrated proxy test
        proxy_status = "Not tested"
        proxy_avg = None

        if size == 100000:

            print("\nTesting integrated proxy filtering...")

            proxy_times = []

            # This domain must be in filters.txt.
            for _ in range(5):

                try:
                    status, elapsed = send_proxy_request(
                        target
                    )

                    proxy_status = status
                    proxy_times.append(elapsed)

                except OSError as error:

                    proxy_status = f"Proxy unavailable: {error}"
                    break

            if proxy_times:

                proxy_avg = statistics.mean(proxy_times)

                print(f"Proxy Response: {proxy_status}")

                print(
                    f"Average Proxy Filtering Time: "
                    f"{proxy_avg:.6f} ms"
                )

            else:

                print(proxy_status)

        results.append({

            "blacklist_size": size,
            "target_position": "last",
            "lookups_per_trial": repetitions,
            "trials": TRIALS,

            "linear_average_ms": list_avg,
            "linear_median_ms": list_median,

            "hash_set_average_ms": set_avg,
            "hash_set_median_ms": set_median,

            "hash_set_speedup": speedup,

            "proxy_status": proxy_status,
            "proxy_average_ms": proxy_avg

        })

    return results


# ---------- SAVE CSV RESULTS ----------

def save_results(results):

    fieldnames = [
        "blacklist_size",
        "target_position",
        "lookups_per_trial",
        "trials",
        "linear_average_ms",
        "linear_median_ms",
        "hash_set_average_ms",
        "hash_set_median_ms",
        "hash_set_speedup",
        "proxy_status",
        "proxy_average_ms"
    ]

    with open(
        OUTPUT_CSV,
        "w",
        newline="",
        encoding="utf-8"
    ) as csv_file:

        writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(results)

    print(f"\nResults saved to {OUTPUT_CSV}")


# ---------- GENERATE COMPLEXITY GRAPH ----------

def generate_complexity_graph(results):

    sizes = [
        row["blacklist_size"]
        for row in results
    ]

    linear_times = [
        row["linear_average_ms"]
        for row in results
    ]

    hash_times = [
        row["hash_set_average_ms"]
        for row in results
    ]

    plt.figure(figsize=(10, 6))

    plt.plot(
        sizes,
        linear_times,
        marker="o",
        linewidth=2,
        label="Linear Search O(N)"
    )

    plt.plot(
        sizes,
        hash_times,
        marker="s",
        linewidth=2,
        label="Hash Set O(1) Average"
    )

    plt.title("Experiment 4: Blacklist Lookup Complexity")

    plt.xlabel("Number of Blacklisted Domains")

    plt.ylabel("Average Lookup Time (milliseconds)")

    plt.xticks(
        sizes,
        [f"{size:,}" for size in sizes]
    )

    plt.grid(True, linestyle="--", alpha=0.5)

    plt.legend()

    plt.tight_layout()

    plt.savefig(
        OUTPUT_GRAPH,
        dpi=200
    )

    plt.close()

    print(f"Graph saved to {OUTPUT_GRAPH}")


# ---------- GENERATE PROXY GRAPH ----------

def generate_proxy_graph(results):

    proxy_results = [
        row for row in results
        if row["proxy_average_ms"] is not None
    ]

    if not proxy_results:
        print(
            "Proxy graph skipped: no successful proxy measurements."
        )
        return

    sizes = [
        row["blacklist_size"]
        for row in proxy_results
    ]

    times = [
        row["proxy_average_ms"]
        for row in proxy_results
    ]

    plt.figure(figsize=(8, 5))

    plt.bar(
        [str(size) for size in sizes],
        times
    )

    plt.title("Experiment 4: Integrated Proxy Filtering")

    plt.xlabel("Blacklist Size")

    plt.ylabel("Average Proxy Response Time (milliseconds)")

    plt.tight_layout()

    plt.savefig(
        OUTPUT_PROXY_GRAPH,
        dpi=200
    )

    plt.close()

    print(f"Proxy graph saved to {OUTPUT_PROXY_GRAPH}")


# ---------- PRINT SUMMARY ----------

def print_summary(results):

    print("\n" + "=" * 90)
    print("EXPERIMENT 4: FINAL RESULTS")
    print("=" * 90)

    print(
        f"{'Blacklist':<15}"
        f"{'Linear (ms)':<20}"
        f"{'Hash Set (ms)':<20}"
        f"{'Speedup':<15}"
    )

    print("-" * 90)

    for row in results:

        print(
            f"{row['blacklist_size']:<15,}"
            f"{row['linear_average_ms']:<20.9f}"
            f"{row['hash_set_average_ms']:<20.9f}"
            f"{row['hash_set_speedup']:<15.2f}x"
        )

    print("=" * 90)


# ---------- MAIN PROGRAM ----------

if __name__ == "__main__":

    try:

        benchmark_results = run_experiment()

        save_results(benchmark_results)

        generate_complexity_graph(benchmark_results)

        generate_proxy_graph(benchmark_results)

        print_summary(benchmark_results)

        print("\nExperiment 4 completed.")

    except KeyboardInterrupt:

        print("\nExperiment interrupted.")

    except Exception as error:

        print(f"\nExperiment failed: {error}")
