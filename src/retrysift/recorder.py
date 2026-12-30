# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Two byte pumps and a single SQLite consumer with bounded, lossy observation."""

from __future__ import annotations

import os
import queue
import select
import signal
import subprocess
import threading
import time
import uuid
from contextlib import suppress

from . import store
from .observer import Chunk, Observer

CHUNK_SIZE = 16 * 1024
QUEUE_SIZE = 128
SHUTDOWN_WAIT = 2.0


def warn(message: str) -> None:
    with suppress(OSError):
        os.write(2, f"retrysift: {message}\n".encode("ascii"))


class Capture:
    def __init__(self, server: str | None, run: str | None, capture: str):
        self.server, self.run, self.capture = server, run, capture
        self.cid = uuid.uuid4().hex
        self.started = time.time_ns()
        self.queue: queue.Queue[Chunk] = queue.Queue(QUEUE_SIZE)
        self.lock = threading.Lock()
        self.ended = threading.Event()
        self.abort = False
        self.stopped = False
        self.dropped = self.size = 0
        self.thread = threading.Thread(target=self.observe, daemon=True)
        self.thread.start()

    def offer(self, client: bool, data: bytes) -> None:
        # Only the two pumps contend here. No disk, parsing, logging or blocking put.
        with self.lock:
            if self.ended.is_set():
                return
            if not self.stopped:
                try:
                    self.queue.put_nowait(Chunk(client, data, time.time_ns(), time.monotonic_ns()))
                    return
                except queue.Full:
                    # Keep a valid prefix. Never concatenate bytes across a gap.
                    self.stopped = True
            self.dropped += 1
            self.size += len(data)

    def observe(self) -> None:
        try:
            with store.connect() as db:
                # Keep WAL checkpoints durable while avoiding an fsync per request and response.
                db.execute("PRAGMA synchronous=NORMAL")
                if not store.register(
                    db, self.cid, self.run, self.server, self.capture, self.started
                ):
                    warn("run unavailable. Recording as a standalone connection.")
                observer = Observer(db, self.cid, self.capture == "redacted")
                while True:
                    try:
                        chunk = self.queue.get(timeout=0.025)
                    except queue.Empty:
                        if self.ended.is_set() and self.queue.empty():
                            break
                        continue
                    observer.feed(chunk)
                    if self.ended.is_set() and self.queue.empty():
                        break
                complete = observer.finalize() and not (self.abort or self.dropped)
                store.close_connection(
                    db,
                    self.cid,
                    self.end_time,
                    self.status,
                    complete,
                    self.dropped,
                    self.size,
                    observer.bad,
                )
                if not complete:
                    warn(
                        f"incomplete capture ({self.dropped} dropped chunks, {observer.bad} invalid frames)."
                    )
        except Exception:
            # Observer failure must never expose a traceback containing a payload or stop a pump.
            self.stopped = True
            warn("recording unavailable or incomplete. Check private storage and permissions.")

    def close(self, status: int, interrupted: bool) -> None:
        with self.lock:
            self.status = status
            self.abort = interrupted or status != 0
            self.end_time = time.time_ns()
            self.ended.set()
        self.thread.join(SHUTDOWN_WAIT)
        if self.thread.is_alive():
            self.abort = True
            warn("observer shutdown timed out. Capture may be incomplete.")


def write_all(fd: int, data: bytes) -> None:
    remaining = memoryview(data)
    while remaining:
        written = os.write(fd, remaining)
        if written <= 0:
            raise BrokenPipeError
        remaining = remaining[written:]


def proxy(command: list[str], server: str | None, run: str | None, capture: str) -> int:
    if os.name == "nt":
        import msvcrt

        for fd in (0, 1):
            msvcrt.setmode(fd, os.O_BINARY)
    try:
        child = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, shell=False
        )
    except (OSError, ValueError) as exc:
        warn("could not start the child command.")
        return 127 if isinstance(exc, FileNotFoundError) else 126
    assert child.stdin is not None and child.stdout is not None
    recorder = Capture(server, run, capture)
    broken = threading.Event()
    stop_input = threading.Event()
    input_closed = threading.Event()
    interrupted = 0

    def interrupt(signum: int, _frame: object) -> None:
        nonlocal interrupted
        interrupted = signum

    def pump(client: bool) -> None:
        pipe = child.stdin if client else child.stdout
        assert pipe is not None
        src, dst = (0, pipe.fileno()) if client else (pipe.fileno(), 1)
        try:
            while not (client and stop_input.is_set()):
                if not client and os.name == "posix":
                    # A descendant might inherit stdout. Once the direct child
                    # has exited, drain ready bytes without waiting on that FD.
                    if not select.select([src], [], [], 0.1)[0]:
                        if stop_input.is_set():
                            broken.set()
                            break
                        continue
                data = os.read(src, CHUNK_SIZE)
                if not data or (client and stop_input.is_set()):
                    break
                recorder.offer(client, data)
                write_all(dst, data)
        except BrokenPipeError:
            # A server can close its input and still have output to flush.
            (input_closed if client else broken).set()
        except OSError:
            broken.set()
        finally:
            with suppress(OSError):
                pipe.close()

    handlers = {s: signal.signal(s, interrupt) for s in (signal.SIGINT, signal.SIGTERM)}
    reader = threading.Thread(target=pump, args=(True,), daemon=True)
    writer = threading.Thread(target=pump, args=(False,), daemon=True)
    reader.start()
    writer.start()
    try:
        closed_since = None
        while child.poll() is None:
            if input_closed.is_set() and closed_since is None:
                closed_since = time.monotonic()
            expired = closed_since is not None and time.monotonic() - closed_since > 1
            if interrupted or broken.is_set() or expired:
                with suppress(ProcessLookupError):
                    child.terminate()
                try:
                    child.wait(timeout=0.6)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                break
            with suppress(subprocess.TimeoutExpired):
                child.wait(timeout=0.05)
        stop_input.set()
        # An open host stdin must not pin an exited child. Its read thread uses
        # unbuffered OS descriptors only and exits with this CLI process.
        while writer.is_alive() and not interrupted:
            writer.join(0.05)
        if interrupted:
            writer.join(0.5)
        status = child.returncode
        recorder.close(
            status,
            bool(interrupted or broken.is_set() or input_closed.is_set() or writer.is_alive()),
        )
        if interrupted:
            return 128 + interrupted
        return 128 - status if status < 0 else status
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
