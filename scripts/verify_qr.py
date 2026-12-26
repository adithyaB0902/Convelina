"""Offline seal check: python3 scripts/verify_qr.py qr.txt public_key.pem"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.attest import verify
p = verify(Path(sys.argv[1]).read_text().strip(), Path(sys.argv[2]).read_text())
print(p if p else "INVALID"); sys.exit(0 if p else 1)
