"""Non-queuing admission for bounded, dedicated workload executors."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import BoundedSemaphore

from app.core.errors import APIError


class Workload:
    def __init__(self, name: str, capacity: int):
        self._slots = BoundedSemaphore(capacity)
        self._executor = ThreadPoolExecutor(max_workers=capacity, thread_name_prefix=name)

    @contextmanager
    def reserve(self):
        if not self._slots.acquire(blocking=False):
            raise APIError(503, "WORKLOAD_BUSY", "This workload is at capacity. Retry later.")
        lease = _Lease(self._slots, self._executor)
        try:
            yield lease
        finally:
            if not lease.submitted:
                self._slots.release()


class _Lease:
    def __init__(self, slots, executor):
        self.slots = slots
        self.executor = executor
        self.submitted = False

    async def run(self, function, *args, **kwargs):
        if self.submitted:
            raise RuntimeError("A workload reservation can only be used once.")
        future = self.executor.submit(function, *args, **kwargs)
        self.submitted = True
        # The worker owns the slot until it actually finishes, even if the
        # requesting coroutine is cancelled or disconnected.
        future.add_done_callback(lambda _future: self.slots.release())
        wrapped = asyncio.wrap_future(future)
        try:
            return await asyncio.shield(wrapped)
        except asyncio.CancelledError:
            wrapped.add_done_callback(lambda done: None if done.cancelled() else done.exception())
            raise
