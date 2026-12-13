"""A bounded FIFO of single-turn workers. Only the GTK thread mutates the queue."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

from gi.repository import GLib

HERE = Path(__file__).resolve().parent


def stop(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def write(proc, payload):
    try:
        print(json.dumps(payload) if isinstance(payload, dict) else payload, file=proc.stdin, flush=True)
    except (OSError, ValueError):
        pass


def spawn(command, callback):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, start_new_session=True, cwd=HERE)

    def read_events():
        with proc.stdout:
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                GLib.idle_add(callback, proc, event)
        proc.wait()
        proc.stdin.close()
        GLib.idle_add(callback, proc, {'event': 'exit'})

    threading.Thread(target=read_events, daemon=True).start()
    return proc


@dataclass(eq=False)
class Task:
    question: str
    session: str
    settings: dict
    dictate: bool = False
    state: str = 'Queued'
    proc: subprocess.Popen | None = None
    review: dict | None = None
    result: str = ''
    spoken: str = ''
    done: bool = False
    row: int | None = None


class Queue:
    def __init__(self, owner):
        self.owner = owner
        self.items = []
        self.reviews = []

    @property
    def active(self):
        return [item for item in self.items if not item.done]

    def submit(self, question, dictate):
        task = Task(question, self.owner.history.session, self.owner.prefs.copy(), dictate)
        self.items.append(task)
        self.pump()
        return task

    def pump(self):
        if self.owner.closed:
            return
        slots = self.owner.prefs['parallel'] - sum(bool(t.proc) for t in self.active)
        for task in self.active:
            if slots <= 0:
                break
            if task.proc:
                continue
            task.proc = spawn([sys.executable, str(HERE / 'engine.py')], self.event)
            task.state = 'Thinking'
            slots -= 1
            # Queued work keeps its project, but respects revoked permissions.
            for key in ('desktop', 'memory', 'recall', 'skills', 'office', 'media', 'google', 'social', 'instagram', 'github'):
                task.settings[key] &= self.owner.prefs[key]
            if self.owner.prefs['screen'] == 'On request' or task.settings['screen'] == 'Live window':
                task.settings['screen'] = self.owner.prefs['screen']
            write(task.proc, dict(question=task.question, session=task.session, settings=task.settings,
                                  dictate=task.dictate, visible=self.owner.visible))
        for old in [t for t in self.items if t.done][:-60]:
            self.items.remove(old)

    def event(self, proc, data):
        task = next((t for t in self.active if t.proc is proc), None)
        if self.owner.closed or not task:
            return
        event = data['event']
        if event == 'marker':
            self.owner.marker(task, data)
            return
        if event == 'state':
            task.state = data['text']
        elif event == 'approve':
            task.state = 'Needs approval'
            task.review = data
            self.reviews.append(task)
        elif event in ('result', 'error', 'exit'):
            task.row = data.get('row')
            task.spoken = data.get('text', 'The task stopped unexpectedly. Please try again.')
            task.result = '\n\n'.join(filter(None, (task.spoken, data.get('detail'))))
            self.finish(task, ('Cancelled' if task.spoken == 'Cancelled.' else 'Completed')
                        if event == 'result' else 'Failed')
            return
        self.owner.changed(task)

    def finish(self, task, state):
        if task in self.reviews:
            self.reviews.remove(task)
        task.state, task.done, task.proc, task.review = state, True, None, None
        self.pump()
        self.owner.changed(task)

    def decide(self, task, allowed):
        if not task or not task.review or task.done:
            return
        self.reviews.remove(task)
        task.review, task.state = None, 'Working' if allowed else 'Cancelling'
        write(task.proc, 'allow' if allowed else 'deny')
        self.owner.changed(task)

    def cancel(self, task):
        if task.done:
            return
        stop(task.proc)
        task.result = 'Stopped.'
        self.finish(task, 'Cancelled')

    def close(self):
        for task in self.active:
            stop(task.proc)
