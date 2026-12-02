#!/usr/bin/env python3

import socket
import threading
import time
import hmac
import hashlib
import csv
import matplotlib.pyplot as plt

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


# ==================================================
# EXPERIMENT CONFIGURATION
# ==================================================

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8888

ORIGIN_HOST = "127.0.0.1"
ORIGIN_PORT = 8000

SECRET_KEY = b"cs410-benchmark-secret"

PAYLOAD_SIZES = [1024, 102400]  # 1 KB and 100 KB

HASH_TRIALS = 1000
REQUEST_TRIALS = 100

CSV_FILE = "experiment3_results.csv"


# ==================================================
# GENERATE EXACT-SIZE HTML PAYLOADS
# ==================================================

def create_html_payload(size):

    html_start = (
        b"<!DOCTYPE html>"
        b"<html><head>"
        b'<meta charset="utf-8">'
        b"<title>Proxy Benchmark</title>"
        b"</head><body>"
        b"<h1>HTTP Proxy Benchmark</h1>"
        b"<p>"
    )

    html_end = b"</p></body></html>"

    filler_size = size - len(html_start) - len(html_end)

    if filler_size < 0:
        raise ValueError("Payload size is too small.")

    payload = html_start + (b"A" * filler_size) + html_end

    if len(payload) != size:
        raise ValueError("HTML payload size does not match target.")

    return payload


# ==================================================
# LOCAL ORIGIN SERVER
# RETURNS HTML RESPONSE
# ==================================================

class TestOriginHandler(BaseHTTPRequestHandler):

    protocol_version = "HTTP/1.1"

    def do_POST(self):

        content_length = int(self.headers.get("Content-Length", 0))

        html_body = self.rfile.read(content_length)

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(html_body)))
        self.send_header("Connection", "close")
        self.end_headers()

        self.wfile.write(html_body)

        self.close_connection = True

    def log_message(self, format, *args):
        pass


# ==================================================
# START ORIGIN SERVER
# ==================================================

def start_origin_server():

    server = ThreadingHTTPServer(
        (ORIGIN_HOST, ORIGIN_PORT),
        TestOriginHandler
    )

    server_thread = threading.Thread(
        target=server.serve_forever,
        daemon=True
    )

    server_thread.start()

    time.sleep(0.2)

    print(
        f"Origin server running at "
        f"http://{ORIGIN_HOST}:{ORIGIN_PORT}"
    )

    return server


# ==================================================
# HMAC-SHA256 AUTHENTICATION
# ==================================================

def generate_hmac(payload):

    return hmac.new(
        SECRET_KEY,
        payload,
        hashlib.sha256
    ).hexdigest()


# ==================================================
# CREATE HTTP REQUEST HEADERS
# ==================================================

def create_headers(payload_size, digest=None):

    headers = [
        f"POST http://{ORIGIN_HOST}:{ORIGIN_PORT}/ HTTP/1.1",
        f"Host: {ORIGIN_HOST}:{ORIGIN_PORT}",
        "Content-Type: text/html",
        f"Content-Length: {payload_size}",
        "Connection: close"
    ]

    if digest is not None:
        headers.append(f"X-Proxy-Auth: {digest}")

    return (
        "\r\n".join(headers) + "\r\n\r\n"
    ).encode("iso-8859-1")


# ==================================================
# SEND REQUEST THROUGH ACTUAL PROXY
# ==================================================

def send_proxy_request(payload, headers, expected_size):

    request = headers + payload

    with socket.create_connection(
        (PROXY_HOST, PROXY_PORT),
        timeout=5
    ) as proxy_socket:

        proxy_socket.settimeout(10)

        proxy_socket.sendall(request)

        response = b""

        while True:

            chunk = proxy_socket.recv(65536)

            if not chunk:
                break

            response += chunk

    if b"200 OK" not in response:
        raise RuntimeError(
            f"Proxy request failed: {response[:300]!r}"
        )

    if b"\r\n\r\n" not in response:
        raise RuntimeError("Invalid HTTP response.")

    response_headers, response_body = response.split(
        b"\r\n\r\n",
        1
    )

    if len(response_body) != expected_size:
        raise RuntimeError(
            f"Incorrect HTML response size. "
            f"Expected {expected_size}, "
            f"received {len(response_body)}."
        )

    if not response_body.startswith(b"<!DOCTYPE html>"):
        raise RuntimeError("Response is not the expected HTML document.")

    return response


# ==================================================
# BENCHMARK HMAC HASHING LATENCY
# ==================================================

def benchmark_hashing(payload):

    hash_times = []

    for _ in range(HASH_TRIALS):

        start_time = time.perf_counter_ns()

        generate_hmac(payload)

        end_time = time.perf_counter_ns()

        elapsed_ms = (
            end_time - start_time
        ) / 1_000_000

        hash_times.append(elapsed_ms)

    return sum(hash_times) / len(hash_times)


# ==================================================
# BENCHMARK PROXY REQUEST PERFORMANCE
# ==================================================

def benchmark_proxy(payload, headers):

    request_times = []

    for _ in range(REQUEST_TRIALS):

        start_time = time.perf_counter()

        send_proxy_request(
            payload,
            headers,
            len(payload)
        )

        end_time = time.perf_counter()

        elapsed_ms = (
            end_time - start_time
        ) * 1000

        request_times.append(elapsed_ms)

    return sum(request_times) / len(request_times)


# ==================================================
# RUN EXPERIMENT 3
# ==================================================

def run_experiment():

    print("\n")
    print("=" * 60)
    print("EXPERIMENT 3: HTTP HEADER OVERHEAD BENCHMARK")
    print("=" * 60)

    results = []

    origin_server = start_origin_server()

    try:

        # Verify proxy is running
        try:

            with socket.create_connection(
                (PROXY_HOST, PROXY_PORT),
                timeout=3
            ):
                pass

        except OSError as error:

            raise RuntimeError(
                "Could not connect to the proxy. "
                "Start proxy_server.py first."
            ) from error

        # Run both payload tests
        for size in PAYLOAD_SIZES:

            print("\n" + "-" * 60)

            if size == 1024:
                test_name = "SMALL 1 KB HTML PAYLOAD"
            else:
                test_name = "LARGE 100 KB HTML RESPONSE"

            print(test_name)
            print("-" * 60)

            # Generate exact-size HTML
            payload = create_html_payload(size)

            # Generate HMAC authentication digest
            digest = generate_hmac(payload)

            # Create original and authenticated headers
            original_headers = create_headers(size)

            authenticated_headers = create_headers(
                size,
                digest
            )

            # Calculate header sizes
            original_header_bytes = len(original_headers)

            authenticated_header_bytes = len(
                authenticated_headers
            )

            # Calculate additional authentication bytes
            extra_header_bytes = (
                authenticated_header_bytes -
                original_header_bytes
            )

            # Calculate percentage bandwidth overhead
            bandwidth_overhead = (
                extra_header_bytes / size
            ) * 100

            # Measure hashing latency
            average_hash_time = benchmark_hashing(payload)

            # Measure actual proxy request time
            average_proxy_time = benchmark_proxy(
                payload,
                authenticated_headers
            )

            # Store results
            result = {
                "Payload Type": test_name,
                "Payload Size (bytes)": size,
                "Original Header Bytes": original_header_bytes,
                "Authenticated Header Bytes": authenticated_header_bytes,
                "Extra Header Bytes": extra_header_bytes,
                "Bandwidth Overhead (%)": bandwidth_overhead,
                "Average Hash Time (ms)": average_hash_time,
                "Average Proxy Request Time (ms)": average_proxy_time
            }

            results.append(result)

            # Display results
            print(f"Payload Size: {size:,} bytes")
            print(f"HTML Payload Size: {len(payload):,} bytes")

            print(
                f"Original Header: "
                f"{original_header_bytes} bytes"
            )

            print(
                f"Authenticated Header: "
                f"{authenticated_header_bytes} bytes"
            )

            print(
                f"Extra Authentication Header: "
                f"{extra_header_bytes} bytes"
            )

            print("\nBANDWIDTH OVERHEAD:")

            print(
                f"{extra_header_bytes} / {size} x 100 "
                f"= {bandwidth_overhead:.4f}%"
            )

            print(
                f"Average Hash Time: "
                f"{average_hash_time:.6f} ms"
            )

            print(
                f"Average Proxy Request Time: "
                f"{average_proxy_time:.6f} ms"
            )

        # ==================================================
        # DISPLAY SIDE-BY-SIDE PERCENTAGE COMPARISON
        # ==================================================

        print("\n")
        print("=" * 60)
        print("EXPERIMENT 3: BANDWIDTH OVERHEAD COMPARISON")
        print("=" * 60)

        print(
            f"{'Payload':<25}"
            f"{'Size':<15}"
            f"{'Extra Bytes':<15}"
            f"{'Overhead':<15}"
        )

        print("-" * 70)

        for result in results:

            print(
                f"{result['Payload Type']:<25}"
                f"{result['Payload Size (bytes)']:<15,}"
                f"{result['Extra Header Bytes']:<15}"
                f"{result['Bandwidth Overhead (%)']:.4f}%"
            )

        print("=" * 60)

        # ==================================================
        # SAVE CSV RESULTS
        # ==================================================

        with open(
            CSV_FILE,
            "w",
            newline=""
        ) as csv_file:

            writer = csv.DictWriter(
                csv_file,
                fieldnames=results[0].keys()
            )

            writer.writeheader()
            writer.writerows(results)

        print(f"\nResults saved to {CSV_FILE}")

        # Generate graphs
        generate_graphs(results)

        print("\nExperiment 3 completed successfully.")

    finally:

        origin_server.shutdown()
        origin_server.server_close()


# ==================================================
# GENERATE GRAPHS
# ==================================================

def generate_graphs(results):

    sizes = [
        result["Payload Size (bytes)"]
        for result in results
    ]

    overheads = [
        result["Bandwidth Overhead (%)"]
        for result in results
    ]

    hash_times = [
        result["Average Hash Time (ms)"]
        for result in results
    ]

    proxy_times = [
        result["Average Proxy Request Time (ms)"]
        for result in results
    ]

    labels = [
        "1 KB HTML",
        "100 KB HTML"
    ]

    # --------------------------------------------------
    # GRAPH 1: BANDWIDTH OVERHEAD PERCENTAGES
    # --------------------------------------------------

    plt.figure(figsize=(9, 6))

    bars = plt.bar(
        labels,
        overheads
    )

    plt.title(
        "HTTP Authentication Bandwidth Overhead"
    )

    plt.xlabel("HTML Payload Size")
    plt.ylabel("Bandwidth Overhead (%)")

    plt.grid(
        axis="y",
        linestyle="--",
        alpha=0.4
    )

    for bar, value in zip(bars, overheads):

        plt.annotate(
            f"{value:.4f}%",
            (
                bar.get_x() + bar.get_width() / 2,
                bar.get_height()
            ),
            ha="center",
            va="bottom",
            xytext=(0, 7),
            textcoords="offset points"
        )

    plt.tight_layout()

    plt.savefig(
        "experiment3_overhead.png",
        dpi=300
    )

    plt.close()

    # --------------------------------------------------
    # GRAPH 2: HASHING AND PROXY PERFORMANCE
    # --------------------------------------------------

    plt.figure(figsize=(9, 6))

    x_positions = range(len(sizes))

    width = 0.35

    hash_bars = plt.bar(
        [x - width / 2 for x in x_positions],
        hash_times,
        width,
        label="Average Hash Time"
    )

    proxy_bars = plt.bar(
        [x + width / 2 for x in x_positions],
        proxy_times,
        width,
        label="Average Proxy Request Time"
    )

    plt.xticks(
        list(x_positions),
        labels
    )

    plt.title(
        "Authentication and Proxy Performance"
    )

    plt.xlabel("HTML Payload Size")
    plt.ylabel("Time (milliseconds)")

    plt.legend()

    plt.grid(
        axis="y",
        linestyle="--",
        alpha=0.4
    )

    plt.tight_layout()

    plt.savefig(
        "experiment3_performance.png",
        dpi=300
    )

    plt.close()

    print("\nGraphs generated:")
    print("1. experiment3_overhead.png")
    print("2. experiment3_performance.png")


# ==================================================
# MAIN
# ==================================================

if __name__ == "__main__":

    run_experiment()

