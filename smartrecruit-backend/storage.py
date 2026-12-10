"""SQLite storage, local password configuration, online backup. No AI changes."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3

DEFAULT_DIR = Path(__file__).resolve().parent / 'runtime'

def password_record(password):
    salt = secrets.token_hex(16)
    return {'salt': salt, 'hash': hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=5).hex()}

def verify(password, record):
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(record['salt']), n=16384, r=8, p=5).hex()
    return hmac.compare_digest(digest, record['hash'])

class Store:
    def __init__(self, directory=None):
        self.directory = Path(directory or os.environ.get('SMARTRECRUIT_DATA_DIR', DEFAULT_DIR)).resolve()
        self.path = self.directory / 'smartrecruit.sqlite3'
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()
    def initialize(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.connect() as probe:
            old=probe.execute('PRAGMA user_version').fetchone()[0]
        if old == 1:
            self.backup()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > 2:
                raise RuntimeError('Database schema is newer than this application')
            if version == 0:
                db.execute('CREATE TABLE records (kind TEXT NOT NULL, uid TEXT NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(kind,uid), UNIQUE(kind,key))')
                db.execute('CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)')
                db.execute('CREATE TABLE sessions (token TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires REAL NOT NULL)')
                db.execute('CREATE TABLE attempts (peer TEXT NOT NULL, at REAL NOT NULL)')
                db.execute('PRAGMA user_version=1')
                version=1
            if version == 1:
                db.execute('CREATE TABLE analyses (uid TEXT PRIMARY KEY, candidate TEXT NOT NULL, source TEXT NOT NULL, source_version INTEGER NOT NULL, result TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, confirmed TEXT, confirmed_at TEXT)')
                db.execute('CREATE INDEX analyses_candidate ON analyses(candidate,created)')
                db.execute('PRAGMA user_version=2')

    def configuration(self):
        path = self.directory / 'credentials.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
    def backup(self):
        from datetime import datetime
        destination = self.directory / 'backups' / (datetime.now().strftime('%Y%m%d-%H%M%S-') + secrets.token_hex(3) + '.sqlite3')
        destination.parent.mkdir(exist_ok=True)
        with self.connect() as source:
            target=sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()
        return destination
