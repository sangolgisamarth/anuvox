"""Entry point:  python main.py   ->  http://127.0.0.1:8000"""
import argparse
import threading
import webbrowser

import uvicorn

from anuvox.server import app

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Anuvox local server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    args = ap.parse_args()
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://{args.host}:{args.port}")).start()
    uvicorn.run(app, host=args.host, port=args.port)
