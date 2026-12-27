"""Section vectors in Qdrant, over its REST API, when QDRANT_URL is set; otherwise (or if it cannot be reached)
the same cosine search is done in memory, so the app keeps working."""
import hashlib, json, logging, time, urllib.error, urllib.request
import numpy as np
from . import config

URL = config.env("QDRANT_URL").rstrip("/")
KEY = config.env("QDRANT_API_KEY")
_ready, _retry_at = set(), 0.0

def _call(method, path, body=None):
    req = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"api-key": KEY} if KEY else {})})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)

def _index(name, vectors):
    """Create the collection and load it, unless it already holds every section."""
    try:
        if _call("GET", f"/collections/{name}")["result"].get("points_count") == len(vectors): return
    except urllib.error.HTTPError as e:
        if e.code != 404: raise
        _call("PUT", f"/collections/{name}", {"vectors": {"size": int(vectors.shape[1]), "distance": "Cosine"}})
    for start in range(0, len(vectors), 100):
        _call("PUT", f"/collections/{name}/points?wait=true",
              {"points": [{"id": i, "vector": vectors[i].tolist()} for i in range(start, min(start + 100, len(vectors)))]})

def scores(vectors, query):
    """(one cosine score per section, "qdrant" or "memory")"""
    global _retry_at
    if URL and time.monotonic() >= _retry_at:
        # the name changes with the model or the corpus, so old vectors are never searched
        name = "convelina_law_" + hashlib.sha256(vectors.tobytes()).hexdigest()[:12]
        try:
            if name not in _ready: _index(name, vectors); _ready.add(name)
            found = _call("POST", f"/collections/{name}/points/query", {"query": query.tolist(), "limit": len(vectors), "params": {"exact": True}})["result"]
            out = np.zeros(len(vectors))
            for p in found["points"] if isinstance(found, dict) else found: out[p["id"]] = p["score"]
            return out, "qdrant"
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            _ready.discard(name); _retry_at = time.monotonic() + 30
            logging.getLogger("convelina").warning("Qdrant not used: %s", e)
    return vectors @ query, "memory"

def status():
    return "qdrant" if _ready and time.monotonic() >= _retry_at else "memory"
