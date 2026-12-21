"""Serve both Visit Ready sites (clinic/ and health_plan/), with the headers the agentic-web spec needs.

Run it twice to test the partner link on your computer, in two terminals:
    python serve.py 8081       # health plan: http://localhost:8081/health_plan/
    python serve.py 8080       # clinic: open http://127.0.0.1:8080/clinic/
Port: the first argument, else DATABRICKS_APP_PORT (set by Databricks Apps), else PORT, else 8000.

As a Databricks App (app.yaml), one server hosts both sites. The clinic's published files name
its partner as http://localhost:8081; on Databricks this server swaps that origin for the app's
own https address when it sends those files, so the clinic's agent calls the health plan in the
same app. The files on disk are not changed.
"""
import functools
import http.server
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_PARTNER = b"http://localhost:8081"
PARTNER_FILES = {"/clinic/agent-manifest.json", "/clinic/visit_ready_clinic.network.json", "/clinic/visit_ready_clinic.hocon"}
SAME_ORIGIN = bool(os.environ.get("DATABRICKS_APP_PORT") or os.environ.get("VISIT_READY_SAME_ORIGIN"))


class Handler(http.server.SimpleHTTPRequestHandler):
    """Static files plus Access-Control-Allow-Origin, so other agent sites can read them."""

    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".json": "application/json", ".hocon": "text/plain"}

    def do_GET(self):
        path = self.path.split("?")[0]
        if SAME_ORIGIN and path in PARTNER_FILES:
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
            scheme = self.headers.get("X-Forwarded-Proto") or ("http" if host.startswith(("localhost", "127.0.0.1")) else "https")
            with open(os.path.join(HERE, path.lstrip("/")), "rb") as f:
                body = f.read().replace(LOCAL_PARTNER, f"{scheme}://{host}".encode())
            self.send_response(200)
            self.send_header("Content-Type", "application/json" if path.endswith(".json") else "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        if self.path.split("?")[0].endswith("/runtime/sandbox-worker.js"):
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class DualStackServer(http.server.ThreadingHTTPServer):
    """Listens on IPv6 and IPv4 at once, so both localhost (often ::1 on Windows) and 127.0.0.1 work."""

    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except (AttributeError, OSError):
            pass
        super().server_bind()


def main():
    port = int((sys.argv[1] if len(sys.argv) > 1 else None) or os.environ.get("DATABRICKS_APP_PORT") or os.environ.get("PORT") or 8000)
    handler = functools.partial(Handler, directory=HERE)
    if os.environ.get("DATABRICKS_APP_PORT"):
        # Databricks Apps reach the app over IPv4 on 0.0.0.0.
        server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    else:
        try:
            server = DualStackServer(("::", port), handler)
        except OSError:
            # No IPv6 on this computer: IPv4 only.
            server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"Serving {HERE} on port {port}. Clinic: /clinic/  Health plan: /health_plan/  Press Ctrl+C to stop.", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
