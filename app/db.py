from contextlib import contextmanager
from cryptography.fernet import Fernet, MultiFernet
import json
from . import config
from .pg import Connection

@contextmanager
def session(user_id=None):
    """One transaction. The tenant id is transaction-local, so it cannot leak across pooled connections."""
    conn = Connection(config.DSN)
    try:
        conn.execute("BEGIN")
        if user_id:
            conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", user_id)
        yield conn
        conn.execute("COMMIT")
    finally:
        conn.close()          # an uncommitted transaction is rolled back by the server

def audit(conn, user_id, action, entity_id=None):
    conn.execute("INSERT INTO audit_log(tenant_id, action, entity_id) VALUES ($1,$2,$3)", user_id, action, entity_id)

def cipher() -> MultiFernet:
    """FERNET_KEY may list several keys, newest first: the first encrypts, all of them can decrypt."""
    return MultiFernet([Fernet(k.strip().encode()) for k in config.fernet_key().split(",")])

def seal(obj) -> str:
    return cipher().encrypt(json.dumps(obj).encode()).decode()

def unseal(token: str):
    return json.loads(cipher().decrypt(token.encode()))
