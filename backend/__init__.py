# Multi-Agent Research Assistant - Backend Package
import aiosqlite as _aio
if not hasattr(_aio.Connection, "is_alive"):
    def _is_alive(self) -> bool:
        return self._conn is not None
    _aio.Connection.is_alive = _is_alive

