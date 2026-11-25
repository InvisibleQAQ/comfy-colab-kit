"""Serve a project folder to the Studio page (prompts, segment config.json) with CORS, on 127.0.0.1 only.

usage: cd outputs/<project> && python <repo>/.claude/skills/h3-video-remake/scripts/cors_serve.py [port=18998]
The BrowserOS helper studioSeg reads http://127.0.0.1:<port>/<seg>/config.json and the prompt file through it.
"""
import http.server
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18998
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
