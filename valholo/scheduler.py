"""RGB field-sequential scheduling + external timing-controller protocol.

180 Hz field-sequential (60 Hz/colour) is a TARGET whose feasibility is
decided by measured SLM settle time + scanout, computed here honestly:
if the SLM cannot settle inside a 5.56 ms field, the scheduler reports
the achievable rate instead of pretending. Android cannot provide
deterministic scanout/DRM-master timing on retail devices, so the
preferred physical path is the external FPGA/MCU controller fed by the
packet protocol below; the phone remains the compute engine.
"""
from __future__ import annotations
import struct, zlib
import numpy as np

CHANNEL_ORDER = ("red", "green", "blue")


def field_budget(slm_settle_ms, transfer_ms, laser_switch_ms=0.05,
                 target_field_hz=180.0):
    field_ms = 1000.0 / target_field_hz
    needed = slm_settle_ms + transfer_ms + laser_switch_ms
    return {
        "target_field_hz": target_field_hz,
        "field_period_ms": field_ms,
        "slm_settle_ms": slm_settle_ms,
        "transfer_ms": transfer_ms,
        "laser_switch_ms": laser_switch_ms,
        "total_needed_ms": needed,
        "feasible": needed <= field_ms,
        "achievable_field_hz": min(target_field_hz, 1000.0 / needed),
        "achievable_rgb_hz": min(target_field_hz, 1000.0 / needed) / 3,
        "note": ("feasible at target" if needed <= field_ms else
                 "SLM settle/transfer exceeds field period: rate reduced, "
                 "phase accuracy is NOT sacrificed to hit 180 Hz"),
    }


def frame_schedule(rgb_hz=60.0, fields=9, start_t=0.0):
    """Deterministic field schedule: (t, channel) at 3*rgb_hz."""
    period = 1.0 / (3 * rgb_hz)
    return [(start_t + i * period, CHANNEL_ORDER[i % 3]) for i in range(fields)]


# --- External controller packet protocol (FPGA/MCU fallback) -------------
# Header: magic 'VH', version, channel id, width, height, seq, payload len
# Payload: gray bytes. Trailer: CRC32. Controller must reject bad CRC,
# unknown version, or out-of-order seq gaps beyond its buffer depth, and
# must keep the shutter closed until a full RGB triplet is buffered.
MAGIC = b"VH"
VERSION = 1
CHANNEL_ID = {"red": 0, "green": 1, "blue": 2}


def encode_packet(channel, gray: np.ndarray, seq: int) -> bytes:
    gray = np.asarray(gray, dtype=np.uint8)
    h, w = gray.shape
    header = MAGIC + struct.pack(">BBHHI", VERSION, CHANNEL_ID[channel], w, h, seq)
    payload = gray.tobytes()
    body = header + struct.pack(">I", len(payload)) + payload
    return body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def decode_packet(data: bytes):
    if data[:2] != MAGIC:
        raise ValueError("bad magic")
    version, ch, w, h, seq = struct.unpack(">BBHHI", data[2:12])
    if version != VERSION:
        raise ValueError(f"unsupported protocol version {version}")
    (plen,) = struct.unpack(">I", data[12:16])
    payload = data[16:16 + plen]
    (crc,) = struct.unpack(">I", data[16 + plen:20 + plen])
    if zlib.crc32(data[:16 + plen]) & 0xFFFFFFFF != crc:
        raise ValueError("CRC mismatch: packet rejected")
    channel = next(k for k, v in CHANNEL_ID.items() if v == ch)
    return {"channel": channel, "seq": seq,
            "gray": np.frombuffer(payload, dtype=np.uint8).reshape(h, w)}
