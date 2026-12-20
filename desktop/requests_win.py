"""Cooperative cancellation and progress for local analysis and instrument downloads."""
import threading


class Cancelled(ValueError):
    pass


class Request:
    def __init__(self, notify=lambda phase: None):
        self.notify=notify
        self.stopped=threading.Event()

    def cancel(self):
        self.stopped.set()

    def check(self):
        if self.stopped.is_set():
            raise Cancelled('処理を中止しました。')

    def phase(self, name):
        self.check()
        self.notify(name)
        self.check()
