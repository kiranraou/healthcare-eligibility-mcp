"""Serve this agentic site's static files, with the CORS header the agentic-web spec needs.

Used by the Databricks App (app.yaml) and for local testing:
    python serve.py            # http://localhost:8000
Databricks Apps sets DATABRICKS_APP_PORT; locally PORT or 8000 is used.
"""
import functools
import http.server
import os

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


def main():
    port = int(os.environ.get("DATABRICKS_APP_PORT") or os.environ.get("PORT") or 8000)
    handler = functools.partial(Handler, directory=HERE)
    print(f"Serving {HERE} on port {port}")
    http.server.ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()


if __name__ == "__main__":
    main()
