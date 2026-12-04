#!/usr/bin/env python3


import socket
import threading
import urllib.parse
import hmac
import hashlib
import os

HOST = "127.0.0.1"
PORT = 8888

SECRET_KEY = b"cs410-benchmark-secret"

# Blacklist configuration
FILTERS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "filters.txt"
)


def load_blacklist():
    """Load blacklisted domains into a hash set."""

    if not os.path.exists(FILTERS_FILE):
        raise FileNotFoundError(
            f"Blacklist file not found: {FILTERS_FILE}"
        )

    blacklist = set()

    with open(
        FILTERS_FILE,
        "r",
        encoding="utf-8"
    ) as file:

        for line in file:
            domain = line.strip().lower()

            # Ignore blank lines and comments
            if not domain or domain.startswith("#"):
                continue

            # Normalize domain entries
            domain = domain.rstrip(".")

            blacklist.add(domain)

    print(
        f"[*] Loaded {len(blacklist):,} blacklisted domains",
        flush=True
    )

    return blacklist


def is_blacklisted(domain):
    """
    Check whether a domain is blacklisted.

    Exact hash-set lookup is O(1) average.
    Parent-domain checks also block its subdomains.
    """

    domain = domain.lower().rstrip(".")

    parts = domain.split(".")

    for i in range(len(parts)):
        candidate = ".".join(parts[i:])

        if candidate in BLACKLIST:
            return True

    return False


def send_error(client_conn, status):
    response = (
        f"HTTP/1.1 {status}\r\n"
        "Content-Length: 0\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")

    client_conn.sendall(response)


def handle_client(client_conn):
    try:
        request_data = b""

        # Read complete HTTP headers
        while b"\r\n\r\n" not in request_data:
            chunk = client_conn.recv(4096)

            if not chunk:
                return

            request_data += chunk

        header_part, _, body_part = request_data.partition(
            b"\r\n\r\n"
        )

        lines = header_part.decode(
            "iso-8859-1"
        ).split("\r\n")

        method, target, version = lines[0].split(" ", 2)

        headers = {}

        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                headers[name.lower().strip()] = value.strip()

        content_length = int(
            headers.get("content-length", "0")
        )

        # Read remaining request body
        while len(body_part) < content_length:
            chunk = client_conn.recv(4096)

            if not chunk:
                return

            body_part += chunk

        body_part = body_part[:content_length]

        # Verify HMAC authentication
        received_digest = headers.get("x-proxy-auth")

        if not received_digest:
            print("[!] Request rejected: missing authentication")
            send_error(client_conn, "403 Forbidden")
            return

        expected_digest = hmac.new(
            SECRET_KEY,
            body_part,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(
            received_digest,
            expected_digest
        ):
            print("[!] Request rejected: invalid authentication")
            send_error(client_conn, "403 Forbidden")
            return

        # Determine destination
        parsed = urllib.parse.urlparse(target)

        origin_host = parsed.hostname

        try:
            origin_port = parsed.port or 80
        except ValueError:
            send_error(client_conn, "400 Bad Request")
            return

        origin_path = urllib.parse.urlunparse(
            ("", "", parsed.path or "/", "", parsed.query, "")
        )

        if not origin_host:
            send_error(client_conn, "400 Bad Request")
            return

        # ==========================================
        # BLACKLIST FILTER
        # ==========================================

        if is_blacklisted(origin_host):
            print(
                f"[BLOCKED] {origin_host} is blacklisted",
                flush=True
            )

            send_error(client_conn, "403 Forbidden")
            return

        print(
            f"[ALLOWED] {origin_host}",
            flush=True
        )

        # ==========================================
        # REBUILD FORWARDED REQUEST
        # ==========================================

        forwarded_lines = [
            f"{method} {origin_path} {version}"
        ]

        has_connection = False

        for line in lines[1:]:
            lower = line.lower()

            if lower.startswith("proxy-connection:"):
                continue

            if lower.startswith("x-proxy-auth:"):
                continue

            if lower.startswith("connection:"):
                forwarded_lines.append("Connection: close")
                has_connection = True
            else:
                forwarded_lines.append(line)

        if not has_connection:
            forwarded_lines.append("Connection: close")

        forwarded_req = (
            "\r\n".join(forwarded_lines) + "\r\n\r\n"
        ).encode("iso-8859-1") + body_part

        # ==========================================
        # FORWARD REQUEST
        # ==========================================

        with socket.create_connection(
            (origin_host, origin_port),
            timeout=10
        ) as origin_conn:

            origin_conn.sendall(forwarded_req)

            while True:
                response = origin_conn.recv(4096)

                if not response:
                    break

                client_conn.sendall(response)

    except Exception as error:
        print("Proxy error:", error, flush=True)

        try:
            send_error(client_conn, "502 Bad Gateway")
        except OSError:
            pass

    finally:
        client_conn.close()


def main():
    global BLACKLIST

    # Load blacklist before accepting requests
    BLACKLIST = load_blacklist()

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server_sock:

        server_sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server_sock.bind((HOST, PORT))
        server_sock.listen(128)

        print(
            f"[*] Proxy listening on http://{HOST}:{PORT}",
            flush=True
        )

        print(
            "[*] Blacklist filtering is enabled",
            flush=True
        )

        while True:
            client_conn, _ = server_sock.accept()

            threading.Thread(
                target=handle_client,
                args=(client_conn,),
                daemon=True
            ).start()


if __name__ == "__main__":
    main()
