#!/usr/bin/env python3
import socket
import threading
import urllib.parse

HOST = '127.0.0.1'
PORT = 8888


def handle_client(client_conn):
    try:
        request_data = b''
        while b'\r\n\r\n' not in request_data:
            chunk = client_conn.recv(4096)
            if not chunk:
                break
            request_data += chunk
        if not request_data:
            return

        header_part, _, body_part = request_data.partition(b'\r\n\r\n')
        lines = header_part.decode('iso-8859-1').split('\r\n')
        method, target, version = lines[0].split(' ', 2)

        parsed = urllib.parse.urlparse(target)
        origin_host = parsed.hostname
        origin_port = parsed.port or 80
        origin_path = urllib.parse.urlunparse(('', '', parsed.path or '/', '', parsed.query, ''))

        if not origin_host:
            for line in lines[1:]:
                if line.lower().startswith('host:'):
                    host_val = line.split(':', 1)[1].strip()
                    if ':' in host_val:
                        origin_host, p = host_val.split(':', 1)
                        origin_port = int(p)
                    else:
                        origin_host = host_val
                    break

        if not origin_host:
            client_conn.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
            return

        forwarded_lines = [f"{method} {origin_path} {version}"]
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

        forwarded_req = ("\r\n".join(forwarded_lines) + "\r\n\r\n").encode('iso-8859-1') + body_part

        with socket.create_connection((origin_host, origin_port), timeout=5.0) as origin_conn:
            origin_conn.sendall(forwarded_req)
            while True:
                resp_chunk = origin_conn.recv(4096)
                if not resp_chunk:
                    break
                client_conn.sendall(resp_chunk)
    except Exception:
        pass
    finally:
        client_conn.close()


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind((HOST, PORT))
        server_sock.listen(128)
        print(f"[*] Proxy server listening on http://{HOST}:{PORT}", flush=True)
        while True:
            client_conn, _ = server_sock.accept()
            threading.Thread(target=handle_client, args=(client_conn,), daemon=True).start()


if __name__ == '__main__':
    main()