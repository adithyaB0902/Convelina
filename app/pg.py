"""Small PostgreSQL driver over libpq (ctypes). All values go through PQexecParams, never string formatting."""
import ctypes, ctypes.util, json
from ctypes import c_char_p, c_int, c_void_p

_lib = ctypes.CDLL(ctypes.util.find_library("pq") or "libpq.so.5")
def _f(name, res, *args):
    fn = getattr(_lib, name); fn.restype = res; fn.argtypes = list(args); return fn
_connect = _f("PQconnectdb", c_void_p, c_char_p)
_status = _f("PQstatus", c_int, c_void_p)
_err = _f("PQerrorMessage", c_char_p, c_void_p)
_finish = _f("PQfinish", None, c_void_p)
_exec = _f("PQexec", c_void_p, c_void_p, c_char_p)
_params = _f("PQexecParams", c_void_p, c_void_p, c_char_p, c_int, c_void_p, ctypes.POINTER(c_char_p), c_void_p, c_void_p, c_int)
_rstatus = _f("PQresultStatus", c_int, c_void_p)
_rerr = _f("PQresultErrorMessage", c_char_p, c_void_p)
_ntuples = _f("PQntuples", c_int, c_void_p)
_nfields = _f("PQnfields", c_int, c_void_p)
_fname = _f("PQfname", c_char_p, c_void_p, c_int)
_ftype = _f("PQftype", ctypes.c_uint, c_void_p, c_int)
_value = _f("PQgetvalue", c_char_p, c_void_p, c_int, c_int)
_isnull = _f("PQgetisnull", c_int, c_void_p, c_int, c_int)
_clear = _f("PQclear", None, c_void_p)

class DBError(Exception):
    pass

_CAST = {16: lambda v: v == "t", 20: int, 21: int, 23: int, 700: float, 701: float, 114: json.loads, 3802: json.loads}

class Connection:
    def __init__(self, dsn: str):
        self.c = _connect(dsn.encode())
        if _status(self.c) != 0:
            msg = _err(self.c).decode(); _finish(self.c); raise DBError(msg)

    def _result(self, r):
        try:
            if _rstatus(r) not in (1, 2):
                raise DBError(_rerr(r).decode() or _err(self.c).decode())
            cols = [(_fname(r, i).decode(), _CAST.get(_ftype(r, i), str)) for i in range(_nfields(r))]
            return [{n: None if _isnull(r, row, i) else cast(_value(r, row, i).decode())
                     for i, (n, cast) in enumerate(cols)} for row in range(_ntuples(r))]
        finally:
            _clear(r)

    def script(self, sql: str):
        return self._result(_exec(self.c, sql.encode()))

    def execute(self, sql: str, *params):
        """Use $1, $2 ... placeholders."""
        def enc(v):
            if v is None: return None
            if isinstance(v, bool): return b"t" if v else b"f"
            if isinstance(v, (bytes, bytearray)): return b"\\x" + bytes(v).hex().encode()
            if isinstance(v, (dict, list)): return json.dumps(v).encode()
            return str(v).replace("\x00", "").encode()
        arr = (c_char_p * len(params))(*[enc(p) for p in params])
        return self._result(_params(self.c, sql.encode(), len(params), None, arr, None, None, 0))

    def close(self):
        if self.c: _finish(self.c); self.c = None
