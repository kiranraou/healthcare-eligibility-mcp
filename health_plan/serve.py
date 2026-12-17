"""Serve this agentic site's static files, with the CORS header the agentic-web spec needs.

Used by the Databricks App (app.yaml) and for local testing:
    python serve.py 8080       # then open http://127.0.0.1:8080/
Port: the first argument, else DATABRICKS_APP_PORT (set by Databricks Apps), else PORT, else 8000.
"""
import functools
import http.server
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


class Handler(http.server.SimpleHTTPRequestHandler):
    """Static files plus Access-Control-Allow-Origin, so other agent sites can read them."""

    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".json": "application/json", ".hocon": "text/plain"}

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
    print(f"Serving {HERE} on port {port}. Press Ctrl+C to stop.")
    try:
        server = DualStackServer(("::", port), handler)
    except OSError:
        # No IPv6 on this computer: IPv4 only.
        server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
