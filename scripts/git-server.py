#!/usr/bin/env python3
"""Serve one Git repository read-only over HTTP, for scripts/test-cluster. Usage: git-server.py REPOSITORY PORT"""
import gzip
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPOSITORY, PORT = sys.argv[1], int(sys.argv[2])
SERVICE = "git-upload-pack"


class Handler(BaseHTTPRequestHandler):
    def reply(self, kind, body):
        self.send_response(200)
        self.send_header("Content-Type", f"application/x-{SERVICE}-{kind}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.path.endswith(f"/info/refs?service={SERVICE}"):
            return self.send_error(404)
        refs = subprocess.run(["git", "upload-pack", "--stateless-rpc", "--advertise-refs", REPOSITORY],
                              check=True, capture_output=True).stdout
        self.reply("advertisement", b"001e# service=git-upload-pack\n0000" + refs)

    def do_POST(self):
        if not self.path.endswith(f"/{SERVICE}"):
            return self.send_error(404)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        self.reply("result", subprocess.run(["git", "upload-pack", "--stateless-rpc", REPOSITORY],
                                            input=body, capture_output=True).stdout)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("", PORT), Handler).serve_forever()
