"""Database connections. A few stay open and are reused: opening a secure one to a cloud database is slow."""
import threading

import mysql.connector
from mysql.connector import pooling

import config

_pool = None
_lock = threading.Lock()


def get_db():
    """A connection; close() hands it back. If all are busy, or the pool can't start, open a plain one."""
    global _pool
    try:
        if _pool is None:
            with _lock:
                if _pool is None:
                    _pool = pooling.MySQLConnectionPool(pool_name="sadhana", pool_size=6, pool_reset_session=True,
                                                        **config.db_connect_args())
        return _pool.get_connection()
    except mysql.connector.Error:
        return mysql.connector.connect(**config.db_connect_args())
