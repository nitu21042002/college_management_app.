"""SQLite helpers (SQL is used directly; pandas reads via the same connection)."""
import os
import sqlite3

import pandas as pd
from flask import g

import config


def get_db():
    if "db" not in g:
        os.makedirs(config.INSTANCE_DIR, exist_ok=True)
        g.db = sqlite3.connect(config.DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def df(sql, args=()):
    """Run SQL and return a pandas DataFrame."""
    return pd.read_sql_query(sql, get_db(), params=args)


def init_db(path=None):
    """Create tables from schema.sql (standalone connection, no Flask context)."""
    path = path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path)
    with open(os.path.join(config.BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        con.executescript(f.read())
    con.commit()
    con.close()
