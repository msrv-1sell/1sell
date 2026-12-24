"""Probe the shared-host nginx template using only synthetic cookies and Unix sockets."""

import argparse
from contextlib import contextmanager
from http.client import HTTPResponse
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SELLER = "__Host-1sell-access=fixture_S-1"
BUYER = "__Host-sf_buyer=fixture; __Host-sf_oauth_google=fixture; __Host-sf_oauth_vk=fixture"
LEGACY = "sf_buyer=fixture; sf_oauth_google=fixture; sf_oauth_vk=fixture"
CART = "cart_id=fixture; guest_token=fixture; sf_guest_order_fake=fixture"
# Incoming, storefront/media upstream, dashboard upstream.
CASES = (
    ("", "", ""),
    (SELLER, "", SELLER),
    (BUYER, BUYER, ""),
    (LEGACY, LEGACY, ""),
    (CART, CART, ""),
    (f"{SELLER}; {BUYER}; {CART}", f"{BUYER}; {CART}", SELLER),
    (f"{BUYER}; {SELLER}; {LEGACY}", f"{BUYER}; {LEGACY}", SELLER),
    (f"{LEGACY}; {CART};{SELLER}", f"{LEGACY}; {CART}", SELLER),
    (f"1sell-access=legacy; {BUYER}", BUYER, ""),
    (f"other_{SELLER}; future_session=fixture", f"other_{SELLER}; future_session=fixture", ""),
)


def prepare(directory):
    subprocess.run(["openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,DNS:extra-shop.example.test",
                    "-keyout", directory / "server.key", "-out", directory / "server.crt"],
                   capture_output=True, check=True)
    config = (ROOT / "deploy/nginx.conf").read_text()
    config = config.replace("__STORE_HOST__", "localhost").replace("__SELLER_HOST__", "localhost")
    config = config.replace("/etc/onesell/tls", str(directory))
    # Keep both TLS virtual hosts, SNI checks, header filters and proxy locations.
    for port in (8443, 9443):
        config = config.replace(f"listen {port} ", f"listen unix:{directory}/{port}.sock ")
    for server in ("storefront:3000", "core:8000", "seller:4000"):
        config = config.replace("http://" + server, f"http://unix:{directory}/upstream.sock:")
    # The upstream compares values in memory and never returns or logs them.
    (directory / "nginx.conf").write_text(f"""
daemon off;
master_process off;
pid nginx.pid;
error_log /dev/null;
events {{}}
http {{
    access_log off;
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    {config}
    server {{
        listen unix:{directory}/upstream.sock;
        if ($http_cookie != $http_x_expected) {{ return 400; }}
        if ($arg_lang != $http_accept_language) {{ return 400; }}
        return 204;
    }}
}}
""")


@contextmanager
def nginx(directory, binary):
    options = ["-e", "/dev/null", "-p", str(directory), "-c", str(directory / "nginx.conf")]
    if binary:
        with subprocess.Popen([binary, *options], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                yield
            finally:
                process.terminate()
    else:
        image, = re.findall(r"^    image: (nginx:\S+@sha256:[0-9a-f]{64})$", (ROOT / "compose.yaml").read_text(), re.M)
        container = subprocess.run([
            "docker", "run", "--pull=never", "--network=none", "--detach",
            "--user", f"{os.getuid()}:{os.getgid()}", "--volume", f"{directory}:{directory}",
            "--entrypoint", "nginx", image, *options,
        ], check=True, capture_output=True, text=True).stdout.strip()
        try:
            yield
        finally:
            subprocess.run(["docker", "rm", "-f", container], check=True, capture_output=True)


def check(directory):
    for _ in range(100):
        if (directory / "upstream.sock").exists():
            break
        time.sleep(0.05)
    else:
        raise SystemExit("FAIL NGINX_START")
    tls = ssl.create_default_context(cafile=str(directory / "server.crt"))
    for number, (cookies, store, seller) in enumerate(CASES):
        for port, route, expected in ((8443, "/", store), (8443, "/media/probe", store), (9443, "/", seller)):
            language = "en" if number % 2 else "ru"
            request = f"GET {route}?lang={language} HTTP/1.1\r\nHost: localhost:{port}\r\nAccept-Language: {language}\r\n"
            if cookies:
                request += f"Cookie: {cookies}\r\n"
            if expected:
                request += f"X-Expected: {expected}\r\n"
            with socket.socket(socket.AF_UNIX) as raw:
                raw.settimeout(3)
                raw.connect(str(directory / f"{port}.sock"))
                with tls.wrap_socket(raw, server_hostname="localhost") as conn:
                    conn.sendall((request + "Connection: close\r\n\r\n").encode("ascii"))
                    with HTTPResponse(conn) as response:
                        response.begin()
                        if response.status != 204:
                            raise SystemExit(f"FAIL NGINX_COOKIE_FILTER case={number} port={port} route={route}")
    print(f"PASS NGINX_COOKIE_FILTER {len(CASES) * 3}")
    extra = "extra-shop.example.test"
    for sni, host in (("localhost", extra), (extra, extra), (extra, "localhost")):
        with socket.socket(socket.AF_UNIX) as raw:
            raw.settimeout(3)
            raw.connect(str(directory / "8443.sock"))
            with tls.wrap_socket(raw, server_hostname=sni) as conn:
                conn.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
                with HTTPResponse(conn) as response:
                    response.begin()
                    if response.status != 421:
                        raise SystemExit("FAIL NGINX_UNCONFIGURED_STOREFRONT_HOST")
    print("PASS NGINX_SINGLE_STOREFRONT_HOST 3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", help="Use a local nginx binary instead of the cached Compose image")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="/tmp") as work:
        root = Path(work)
        prepare(root)
        with nginx(root, args.nginx):
            check(root)
