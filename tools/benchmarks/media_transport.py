"""Compare ways to hand screen frames and audio from one process to another.

    python tools/benchmarks/media_transport.py

Synthetic pictures only; nothing is captured. The sender stamps each message,
the receiver touches every byte, and the time in between is reported. Both
sides are Python, so the numbers compare the ways with each other. They do not
predict the Rust side.
"""

from __future__ import annotations

import base64
import io
import json
import multiprocessing as mp
import statistics
import struct
import time
from multiprocessing import shared_memory

import numpy as np
from PIL import Image

HD, UHD = (1920, 1080), (3840, 2160)


def picture(size: tuple[int, int]) -> np.ndarray:
    """Something like a window with text: flat areas and small sharp detail."""
    w, h = size
    frame = np.full((h, w, 4), 245, np.uint8)
    frame[:, : w // 6] = 30
    rng = np.random.default_rng(1)
    for y in range(40, h - 20, 28):
        frame[y : y + 12, w // 5 : w - 60, :3] = (
            rng.integers(0, 2, (12, w - 60 - w // 5, 1), np.uint8) * 200
        )
    return frame


def jpeg(frame: np.ndarray) -> bytes:
    out = io.BytesIO()
    Image.fromarray(frame[..., 2::-1]).resize((1280, 720)).save(out, "JPEG", quality=70)
    return out.getvalue()


def _receiver(way: str, conn, name: str | None, size: int) -> None:
    block = shared_memory.SharedMemory(name) if name else None
    conn.send(b"ready")
    while True:
        data = conn.recv_bytes()
        if data == b"end":
            break
        if way == "json":
            message = json.loads(data)
            sent, body = message["t"], base64.b64decode(message["data"])
        elif way == "binary":
            sent, body = struct.unpack_from("d", data)[0], memoryview(data)[8:]
        else:
            sent, slot = struct.unpack("dq", data)
            body = block.buf[slot * size : (slot + 1) * size]
        np.frombuffer(body, np.uint8).max()  # use every byte
        took = time.perf_counter() - sent
        del body
        conn.send(took)
    if block:
        block.close()


def measure(way: str, payload, count: int) -> tuple[float, float]:
    size = len(payload)
    block = (
        shared_memory.SharedMemory(create=True, size=size * 3)
        if way == "shared"
        else None
    )
    ours, theirs = mp.Pipe()
    child = mp.Process(
        target=_receiver, args=(way, theirs, block.name if block else None, size)
    )
    child.start()
    ours.recv()
    times = []
    try:
        for i in range(count):
            start = time.perf_counter()
            if way == "json":
                text = base64.b64encode(payload).decode()
                ours.send_bytes(json.dumps({"t": start, "data": text}).encode())
            elif way == "binary":
                ours.send_bytes(struct.pack("d", start) + payload)
            else:
                slot = i % 3
                block.buf[slot * size : (slot + 1) * size] = payload
                ours.send_bytes(struct.pack("dq", start, slot))
            times.append(ours.recv() * 1000)
        ours.send_bytes(b"end")
        child.join(10)
    finally:
        if child.is_alive():
            child.kill()
        if block:
            block.close()
            block.unlink()
    times = sorted(times[2:])
    return statistics.median(times), times[int(len(times) * 0.95) - 1]


def main() -> None:
    hd, uhd = picture(HD), picture(UHD)
    cases = [
        ("audio, 20 ms", bytes(640), 400),
        ("JPEG 1280x720", jpeg(hd), 200),
        ("raw 1920x1080", hd.tobytes(), 40),
        ("raw 3840x2160", uhd.tobytes(), 20),
    ]
    print(f"{'payload':<16}{'size':>10}  {'way':<8}{'median ms':>10}{'p95 ms':>9}")
    for label, payload, count in cases:
        for way in ("json", "binary", "shared"):
            mid, high = measure(way, payload, count)
            print(f"{label:<16}{len(payload):>10}  {way:<8}{mid:>10.2f}{high:>9.2f}")

    for label, frame in (("1920x1080", hd), ("3840x2160", uhd)):
        other = frame.copy()
        other[500:540, 900:1200] ^= 255
        start = time.perf_counter()
        for _ in range(10):
            tiles = (frame[::4, ::4] != other[::4, ::4]).any(-1)
        changed = (time.perf_counter() - start) * 100
        start = time.perf_counter()
        for _ in range(5):
            jpeg(frame)
        shrink = (time.perf_counter() - start) * 200
        print(f"{label}: find change {changed:.1f} ms, shrink and JPEG {shrink:.1f} ms")
        assert tiles.any()


if __name__ == "__main__":
    main()
