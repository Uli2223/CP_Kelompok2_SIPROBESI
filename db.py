from contextlib import contextmanager

import mysql.connector
from config import Config


def get_db():
    return mysql.connector.connect(**Config.DB)


def query(sql, params=None, one=False):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        rows = cur.fetchall()
        if one:
            return rows[0] if rows else None
        return rows
    finally:
        cur.close()
        conn.close()


def execute(sql, params=None):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@contextmanager
def transaksi():
    """Beberapa perintah SQL dalam satu transaksi: semua tersimpan, atau semua dibatalkan."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
