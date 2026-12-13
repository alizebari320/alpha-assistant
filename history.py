"""One conversation per activation, with optional local search across sessions."""

import os
import re
import sqlite3
import uuid
from pathlib import Path

DATA = Path(os.getenv('XDG_DATA_HOME', Path.home() / '.local/share')) / 'alpha-assistant'
CONFIG = Path(os.getenv('XDG_CONFIG_HOME', Path.home() / '.config')) / 'alpha-assistant'


class History:
    def __init__(self, path=DATA / 'history.sqlite3'):
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.db = sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS turns USING fts5(
            session UNINDEXED, stamp UNINDEXED, question, answer, tokenize='porter unicode61')''')
        self.session = uuid.uuid4().hex

    def add(self, question, answer):
        with self.db:
            self.db.execute("INSERT INTO turns VALUES (?,datetime('now','localtime'),?,?)",
                            (self.session, question, answer))

    def context(self):
        rows = self.db.execute('SELECT question, answer FROM turns WHERE session=? '
                               'ORDER BY rowid DESC LIMIT 24', (self.session,))
        result = []
        budget = 20000
        for question, answer in rows:
            pair = [question[:3000], answer[:4000]]
            if sum(map(len, pair)) > budget:
                break
            budget -= sum(map(len, pair))
            result.append(pair)
        return result[::-1]

    def search(self, query='', limit=60, previous=False):
        tokens = re.findall(r'\w+', query)[:12]
        sql = 'SELECT session,stamp,question,answer FROM turns WHERE 1'
        args = []
        if previous:
            sql += ' AND session <> ?'
            args.append(self.session)
        if tokens:
            sql += ' AND turns MATCH ? ORDER BY rank, rowid DESC'
            args.append(' OR '.join(f'"{word}"*' for word in tokens))
        else:
            sql += ' ORDER BY rowid DESC'
        return self.db.execute(sql + ' LIMIT ?', (*args, limit)).fetchall()

    def forget(self, session):
        with self.db:
            self.db.execute('DELETE FROM turns WHERE session=?', (session,))
        if self.session == session:
            self.session = uuid.uuid4().hex
