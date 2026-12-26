"""A witness node: keeps checkpoints in an append-only file. Run it on a machine someone else controls.
    python3 scripts/witness.py [port] [file]"""
import json, sys
from pathlib import Path
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

FILE = Path(sys.argv[2] if len(sys.argv) > 2 else "witness.jsonl")

async def add(req):
    body = await req.body()
    if len(body) > 4000: return JSONResponse({"error": "too large"}, 413)
    try: record = {"qr": str(json.loads(body)["qr"])}
    except (ValueError, KeyError, TypeError): return JSONResponse({"error": "invalid"}, 400)
    with FILE.open("a") as f: f.write(json.dumps(record) + "\n")
    return JSONResponse({"stored": True}, 201)

async def listing(req):
    lines = FILE.read_text().splitlines() if FILE.exists() else []
    return JSONResponse([json.loads(x) for x in lines[-200:]])

app = Starlette(routes=[Route("/checkpoints", add, methods=["POST"]), Route("/checkpoints", listing)])
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8011, log_level="warning")
