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
        self.db = sqlite3.connect(path, timeout=10)
        path.chmod(0o600)
        self.db.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS turns USING fts5(
            session UNINDEXED, stamp UNINDEXED, question, answer, tokenize='porter unicode61')''')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS projects(session TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, project TEXT, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS skills(name TEXT PRIMARY KEY COLLATE NOCASE, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workspaces(name TEXT PRIMARY KEY);
        ''')
        self.project = 'Personal'
        self.session = uuid.uuid4().hex

    def switch(self, project):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO workspaces VALUES (?)', (project,))
        self.project = project
        self.session = uuid.uuid4().hex

    def projects(self):
        return [row[0] for row in self.db.execute('''SELECT 'Personal' AS name UNION SELECT name FROM workspaces
            UNION SELECT name FROM projects UNION SELECT project FROM notes WHERE project IS NOT NULL ORDER BY name''')]

    def remove_note(self, note_id):
        with self.db:
            self.db.execute('DELETE FROM notes WHERE id=? AND (project=? OR project IS NULL)', (note_id, self.project))

    def remove_skill(self, name):
        with self.db:
            self.db.execute('DELETE FROM skills WHERE name=?', (name,))

    def relevant(self, question):
        words = set(re.findall(r'\w{3,}', question.casefold()))
        def score(row):
            return len(words.intersection(re.findall(r'\w+', row[2].casefold()))), row[0]
        return [body for _, _, body in sorted(self.notes(), key=score, reverse=True)[:12]]

    def add(self, question, answer):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO projects VALUES (?,?)', (self.session, self.project))
            row = self.db.execute("INSERT INTO turns VALUES (?,datetime('now','localtime'),?,?)",
                                  (self.session, question, answer))
            return row.lastrowid

    def chat(self):
        rows = self.db.execute('SELECT rowid, question, answer FROM turns WHERE session=? '
                               'ORDER BY rowid DESC LIMIT 100', (self.session,))
        return rows.fetchall()[::-1]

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
        sql = '''SELECT session,stamp,question,answer FROM turns
                 WHERE COALESCE((SELECT name FROM projects WHERE projects.session=turns.session),'Personal')=?'''
        args = [self.project]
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
            self.db.execute('DELETE FROM projects WHERE session=?', (session,))
        if self.session == session:
            self.session = uuid.uuid4().hex

    def notes(self):
        return self.db.execute('SELECT id,project,body FROM notes WHERE project=? OR project IS NULL ORDER BY id DESC',
                               (self.project,)).fetchall()

    def remember(self, body, shared=False, note_id=None):
        if not body.strip() or len(body) > 2000:
            raise ValueError('Use 1 to 2,000 characters for a memory.')
        params = (None if shared else self.project, body.strip())
        with self.db:
            if note_id is None:
                self.db.execute('INSERT INTO notes(project,body) VALUES (?,?)', params)
            else:
                self.db.execute('UPDATE notes SET project=?,body=? WHERE id=?', (*params, note_id))

    def skills(self):
        return dict(self.db.execute('SELECT name,body FROM skills ORDER BY name'))

    def teach(self, name, body):
        if not re.fullmatch(r'[\w-]{1,48}', name) or not body.strip() or len(body) > 8000:
            raise ValueError('Use a short skill name without spaces and up to 8,000 characters of instructions.')
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO skills VALUES (?,?)', (name.casefold(), body.strip()))

    def recall(self, question):
        words = [w for w in re.findall(r'\w{4,}', question.casefold()) if w not in {
            'this', 'that', 'will', 'what', 'tell', 'your', 'about', 'please', 'could', 'would',
            'from', 'with', 'have', 'when', 'where', 'which'}]
        if not words:
            return []
        return [[q[:300], a[:550]] for _, _, q, a in self.search(' '.join(words[:8]), 3, True)]
