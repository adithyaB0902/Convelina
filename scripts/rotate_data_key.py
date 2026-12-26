"""Re-encrypts every stored value with the newest key.
1. Make a key:  python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
2. Put it FIRST in FERNET_KEY, followed by a comma and the old key. Restart the app.
3. Back up, then run:  DATABASE_ADMIN_URL="host=... user=postgres dbname=convelina" PYTHONPATH=. python3 scripts/rotate_data_key.py
4. Remove the old key from FERNET_KEY and restart. Keep it offline as long as you keep older backups."""
import os
from app import db
from app.pg import Connection

COLUMNS = [("documents", "extracted_fields"), ("conflicts", "details_enc"), ("correction_drafts", "affidavit_text"),
           ("cases", "resolution_notes"), ("users", "totp_secret")]

def main(dsn):
    c, total = Connection(dsn), 0
    c.execute("BEGIN")                                  # all or nothing
    try:
        for table, column in COLUMNS:
            for r in c.execute(f"SELECT id, {column} AS v FROM {table}"):
                v = r["v"]
                token = (v["enc"] if column == "extracted_fields" else v) or ""
                if not token.startswith("gAAAA"): continue
                new = db.cipher().rotate(token.encode()).decode()
                c.execute(f"UPDATE {table} SET {column}=$1 WHERE id=$2", {"enc": new} if column == "extracted_fields" else new, r["id"])
                total += 1
        c.execute("COMMIT")
    finally:
        c.close()
    return total

if __name__ == "__main__":
    print("Re-encrypted", main(os.environ["DATABASE_ADMIN_URL"]), "values")
