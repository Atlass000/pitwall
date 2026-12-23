"""Read-only optional loopback board. No directory listing, credentials or remote calls."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import re
ROOT=Path(__file__).resolve().parent
SCRIPTS=set(re.findall(r'<script src="([^"]+)"',(ROOT/'Dashboard.html').read_text(encoding='utf8')))
# Requests pick an entry here. They never form a path.
KIND={'.js':'application/javascript','.html':'text/html; charset=utf-8','.json':'application/json'}
FILES={'/'+n:(ROOT/n,KIND[Path(n).suffix]) for n in SCRIPTS|{'Dashboard.html'}}
FILES['/']=FILES['/Dashboard.html'];FILES['/snapshot.json']=(ROOT/'local/standings.json',KIND['.json'])
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host')!='127.0.0.1:8787':return self.send_error(403)
        entry=FILES.get(urlsplit(self.path).path)
        if entry is None:return self.send_error(404)
        file,kind=entry
        if not file.is_file():return self.send_error(404)
        if file.suffix=='.json' and file.stat().st_size>50000:return self.send_error(413)
        try:raw=file.read_bytes()
        except OSError:return self.send_error(503)
        self.send_response(200)
        self.send_header('Content-Type',kind)
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers();self.wfile.write(raw)
if __name__=='__main__':
    print('Open http://127.0.0.1:8787/  |  Ctrl+C to stop')
    ThreadingHTTPServer(('127.0.0.1',8787),Handler).serve_forever()
