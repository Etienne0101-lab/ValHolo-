"""RuntimeBus: bounded-latency topic distribution.

Design intent mirrors the native lock-free ring (core/native): fixed-size
per-topic ring buffers, drop-oldest with counters, monotonic timestamps,
no unbounded allocation after construction. In Python this is thread-safe
via a short lock; the C++ core provides the true lock-free path on device.
"""
from __future__ import annotations
import threading, time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Message:
    topic: str
    payload: object
    t_mono: float = field(default_factory=time.monotonic)
    seq: int = 0


class Topic:
    def __init__(self, name, capacity=64):
        self.name, self.capacity = name, capacity
        self._buf = deque(maxlen=capacity)
        self._seq = 0
        self.dropped = 0
        self.published = 0

    def publish(self, payload, t_mono=None):
        self._seq += 1
        self.published += 1
        if len(self._buf) == self.capacity:
            self.dropped += 1
        msg = Message(self.name, payload,
                      time.monotonic() if t_mono is None else t_mono, self._seq)
        self._buf.append(msg)
        return msg

    def latest(self):
        return self._buf[-1] if self._buf else None

    def since(self, seq):
        return [m for m in self._buf if m.seq > seq]


TOPICS = ("camera.tracking", "camera.measurement", "imu", "pose",
          "optical.measurement", "neural.output", "thermal",
          "slm.frame", "calibration", "health")


class RuntimeBus:
    def __init__(self, capacities=None):
        capacities = capacities or {}
        self._lock = threading.Lock()
        self.topics = {t: Topic(t, capacities.get(t, 64)) for t in TOPICS}

    def publish(self, topic, payload, t_mono=None):
        with self._lock:
            return self.topics[topic].publish(payload, t_mono)

    def latest(self, topic):
        with self._lock:
            return self.topics[topic].latest()

    def health(self):
        with self._lock:
            return {name: {"published": t.published, "dropped": t.dropped,
                           "depth": len(t._buf), "capacity": t.capacity}
                    for name, t in self.topics.items()}
