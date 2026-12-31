"""Starts Pitwall with the page of another build folder, for the browser test of the page Live. Not a test file. Usage: python tests/live_server.py FOLDER"""
import sys

from fastapi.staticfiles import StaticFiles

from pitwall import api
from pitwall.ops import serve

if __name__ == "__main__":
    api.app.router.routes[:] = [r for r in api.app.router.routes if getattr(r, "name", "") != "pages" and getattr(r, "path", None) != ""]
    api.app.mount("/", StaticFiles(directory=sys.argv[1], html=True))
    raise SystemExit(serve(api.app))
