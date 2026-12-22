"""Read-only optional loopback board. No directory listing, credentials or remote calls."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import mimetypes,re
ROOT=Path(__file__).resolve().parent
SCRIPTS=set(re.findall(r'<script src="([^"]+)"',(ROOT/'Dashboard.html').read_text(encoding='utf8')))
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host')!='127.0.0.1:8787':return self.send_error(403)
        name=urlsplit(self.path).path[1:] or 'Dashboard.html'
        if name=='snapshot.json':name='local/standings.json'
        elif name not in SCRIPTS|{'Dashboard.html'}:return self.send_error(404)
        file=(ROOT/name).resolve()
        if not file.is_relative_to(ROOT) or not file.is_file():return self.send_error(404)
        if name.endswith('.json') and file.stat().st_size>50000:return self.send_error(413)
        try:raw=file.read_bytes()
        except OSError:return self.send_error(503)
        self.send_response(200)
        self.send_header('Content-Type','application/javascript' if name.endswith('.js') else mimetypes.guess_type(name)[0] or 'application/octet-stream')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers();self.wfile.write(raw)
if __name__=='__main__':
    print('Open http://127.0.0.1:8787/  |  Ctrl+C to stop')
    ThreadingHTTPServer(('127.0.0.1',8787),Handler).serve_forever()
