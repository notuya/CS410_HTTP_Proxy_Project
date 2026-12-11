
#!/usr/bin/env python3

import socket
import threading
import urllib.parse

HOST = '127.0.0.1'
PORT = 8888


def send_error(client_conn, code, message):
    body = message.encode('utf-8')

    response = (
        f"HTTP/1.1 {code} {message}\r\n"
        "Content-Type: text/plain\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode('iso-8859-1') + body

    try:
        client_conn.sendall(response)
    except OSError:
        pass


def handle_client(client_conn):
    try:
        client_conn.settimeout(10.0)

        # Read the complete HTTP headers.
        request_data = bytearray()

        while b'\r\n\r\n' not in request_data:
            chunk = client_conn.recv(4096)

            if not chunk:
                return

            request_data.extend(chunk)

            if len(request_data) > 65536:
                send_error(client_conn, 431, "Headers too large")
                return

        header_part, _, body_part = bytes(request_data).partition(
            b'\r\n\r\n'
        )

        lines = header_part.decode('iso-8859-1').split('\r\n')

        method, target, version = lines[0].split(' ', 2)

        parsed = urllib.parse.urlparse(target)

        origin_host = parsed.hostname
        origin_port = parsed.port or 80

        origin_path = urllib.parse.urlunparse(
            ('', '', parsed.path or '/', '', parsed.query, '')
        )

        # Find the destination using the Host header if necessary.
        if not origin_host:
            for line in lines[1:]:
                if line.lower().startswith('host:'):
                    host_val = line.split(':', 1)[1].strip()

                    if ':' in host_val:
                        origin_host, port = host_val.rsplit(':', 1)
                        origin_port = int(port)
                    else:
                        origin_host = host_val

                    break

        if not origin_host:
            send_error(client_conn, 400, "Bad Request")
            return

        # Find the expected body size.
        content_length = 0

        for line in lines[1:]:
            if line.lower().startswith('content-length:'):
                content_length = int(
                    line.split(':', 1)[1].strip()
                )

            if line.lower().startswith('transfer-encoding:'):
                send_error(
                    client_conn, 501,
                    "Transfer-Encoding not supported"
                )
                return

        if content_length < 0:
            send_error(client_conn, 400, "Invalid Content-Length")
            return

        # Read the remaining POST body.
        body = bytearray(body_part)

        while len(body) < content_length:
            remaining = content_length - len(body)

            chunk = client_conn.recv(min(4096, remaining))

            if not chunk:
                send_error(client_conn, 400, "Incomplete request body")
                return

            body.extend(chunk)

        if len(body) > content_length:
            send_error(client_conn, 400, "Unexpected extra request data")
            return

        # Rebuild the request headers.
        forwarded_lines = [
            f"{method} {origin_path} {version}"
        ]

        has_connection = False

        for line in lines[1:]:
            lower = line.lower()

            if lower.startswith('proxy-connection:'):
                continue

            if lower.startswith('connection:'):
                forwarded_lines.append("Connection: close")
                has_connection = True
            else:
                forwarded_lines.append(line)

        if not has_connection:
            forwarded_lines.append("Connection: close")

        forwarded_req = (
            "\r\n".join(forwarded_lines) + "\r\n\r\n"
        ).encode('iso-8859-1') + bytes(body)

        # Forward the complete request to the origin.
        with socket.create_connection(
            (origin_host, origin_port), timeout=5.0
        ) as origin_conn:

            origin_conn.settimeout(10.0)
            origin_conn.sendall(forwarded_req)

            # Return the complete origin response.
            while True:
                response_chunk = origin_conn.recv(4096)

                if not response_chunk:
                    break

                client_conn.sendall(response_chunk)

    except Exception as error:
        print(f"[PROXY ERROR] {error}", flush=True)

        try:
            send_error(client_conn, 502, "Bad Gateway")
        except OSError:
            pass

    finally:
        client_conn.close()


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:

        server_sock.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server_sock.bind((HOST, PORT))
        server_sock.listen(128)

        print(
            f"[*] Proxy server listening on http://{HOST}:{PORT}",
            flush=True
        )

        while True:
            client_conn, address = server_sock.accept()

            thread = threading.Thread(
                target=handle_client,
                args=(client_conn,),
                daemon=True
            )

            thread.start()


if __name__ == '__main__':
    main()
