from __future__ import annotations

import math

import numpy as np
import pytest

from core.clap import BLOCK, RATE, ClapDetector, StreamingResampler


@pytest.mark.parametrize("source_rate", [44100, 48000])
def test_streaming_resampler_preserves_target_rate_across_callback_chunks(source_rate):
    samples = np.sin(
        2 * np.pi * 440 * np.arange(source_rate, dtype=np.float32) / source_rate
    )

    whole = StreamingResampler(source_rate, RATE).process(samples)

    streamed = StreamingResampler(source_rate, RATE)
    pieces = [
        streamed.process(samples[start : start + 512])
        for start in range(0, samples.size, 512)
    ]
    chunked = np.concatenate([piece for piece in pieces if piece.size])

    assert chunked.size == RATE
    assert whole.size == RATE
    np.testing.assert_allclose(chunked, whole, rtol=1e-5, atol=1e-6)


def test_resampler_passthrough_at_detector_rate():
    samples = np.array([0.0, 0.25, -0.25, 1.0], dtype=np.float32)
    result = StreamingResampler(RATE, RATE).process(samples)
    np.testing.assert_array_equal(result, samples)


def test_resampler_rejects_invalid_rates():
    with pytest.raises(ValueError):
        StreamingResampler(0, RATE)
    with pytest.raises(ValueError):
        StreamingResampler(RATE, 0)
    with pytest.raises(ValueError):
        StreamingResampler(-16000, RATE)


def test_streaming_resampler_no_bounds_crash_for_8000_to_48000_960_chunks():
    """Regression test: float np.arange previously produced a position == stop
    on callback #1 for (8000 -> 48000) with 960-sample chunks, crashing with
    IndexError on buffer[left + 1]."""
    chunk_size = 960
    callbacks = 20
    total_in = chunk_size * callbacks
    samples = np.sin(
        2 * np.pi * 440 * np.arange(total_in, dtype=np.float32) / 8000
    )

    whole = StreamingResampler(8000, 48000).process(samples)
    streamed = StreamingResampler(8000, 48000)
    pieces = [
        streamed.process(samples[i * chunk_size : (i + 1) * chunk_size])
        for i in range(callbacks)
    ]
    chunked = np.concatenate([piece for piece in pieces if piece.size])

    expected_count = ((total_in - 1) * 48000 - 1) // 8000 + 1
    assert whole.size == expected_count
    assert chunked.size == expected_count
    np.testing.assert_array_equal(chunked, whole)


@pytest.mark.parametrize(
    ("source_rate", "target_rate"),
    [
        (8000, 48000),
        (44100, 16000),
        (48000, 44100),
        (16000, 44100),
    ],
)
@pytest.mark.parametrize(
    "chunk_pattern",
    [
        (1,),
        (2,),
        (3,),
        (1, 0, 2, 1, 3, 5, 1, 7),
        (512,),
        (960,),
    ],
)
def test_streaming_resampler_exact_across_rate_pairs_and_chunk_sizes(
    source_rate, target_rate, chunk_pattern
):
    total_in = 4096
    ramp = np.arange(total_in, dtype=np.float32)

    whole = StreamingResampler(source_rate, target_rate).process(ramp)
    streamed = StreamingResampler(source_rate, target_rate)

    pieces = []
    pos = 0
    idx = 0
    while pos < total_in:
        size = chunk_pattern[idx % len(chunk_pattern)]
        idx += 1
        chunk = ramp[pos : pos + size]
        pos += chunk.size
        out = streamed.process(chunk)
        if out.size:
            pieces.append(out)
        assert streamed._buffer.size <= 1

    chunked = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)

    expected_count = ((total_in - 1) * target_rate - 1) // source_rate + 1
    divisor = math.gcd(source_rate, target_rate)
    step_num = source_rate // divisor
    step_den = target_rate // divisor
    expected_ramp = (
        np.arange(expected_count, dtype=np.int64) * step_num / step_den
    ).astype(np.float32)

    assert whole.size == expected_count
    assert chunked.size == expected_count
    np.testing.assert_array_equal(chunked, whole)
    np.testing.assert_array_equal(chunked, expected_ramp)


def test_streaming_resampler_reset_restores_initial_phase():
    samples = np.sin(
        2 * np.pi * 440 * np.arange(2048, dtype=np.float32) / 44100
    )
    resampler = StreamingResampler(44100, RATE)
    resampler.process(samples[:777])
    resampler.reset()

    after_reset = resampler.process(samples)
    fresh = StreamingResampler(44100, RATE).process(samples)
    np.testing.assert_array_equal(after_reset, fresh)


def test_streaming_resampler_large_coprime_rates_do_not_overflow():
    ramp = np.arange(64, dtype=np.float32)
    resampler = StreamingResampler(10**18 + 3, 10**18 + 7)
    out = resampler.process(ramp)
    assert out.size == 64
    np.testing.assert_allclose(out, ramp, rtol=1e-6, atol=1e-6)


@pytest.mark.parametrize(
    ("source_rate", "target_rate", "chunk_size"),
    [
        (44100, 16000, 512),
        (48000, 44100, 512),
        (16000, 44100, 128),
        (8000, 48000, 128),
    ],
)
def test_streaming_resampler_zero_phase_drift_over_20000_callbacks(
    source_rate, target_rate, chunk_size
):
    callbacks = 20_000
    chunk = np.zeros(chunk_size, dtype=np.float32)
    resampler = StreamingResampler(source_rate, target_rate)

    total_out = 0
    for _ in range(callbacks):
        total_out += resampler.process(chunk).size

    total_in = callbacks * chunk_size
    expected_out = ((total_in - 1) * target_rate - 1) // source_rate + 1
    assert total_out == expected_out

    # Exact rational phase conservation:
    # consumed_total * step_den + phase_num == total_out * step_num
    consumed_total = total_in - resampler._buffer.size
    assert (
        consumed_total * resampler._step_den + resampler._phase_num
        == total_out * resampler._step_num
    )
    assert resampler._buffer.size <= 1


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_clap_detector_block_clock_has_zero_cumulative_drift(rate):
    blocks = 20_000
    detector = ClapDetector(rate=rate)
    silence = np.zeros(BLOCK, dtype=np.float32)
    for _ in range(blocks):
        detector._block(silence)

    assert detector._blocks == blocks
    last_t, _ = detector._hist[-1]
    assert last_t == ((blocks - 1) * BLOCK) / rate


@pytest.mark.parametrize("source_rate", [44100, 48000])
def test_streaming_resampler_feeds_clap_detector_end_to_end(source_rate):
    rng = np.random.default_rng(7)
    duration_s = 3.2
    total_samples = int(source_rate * duration_s)
    audio = (rng.normal(0.0, 0.0005, size=total_samples)).astype(np.float32)

    # Two short, sharp claps at 1.8 s and 2.25 s after the 1.5 s warmup.
    clap_len = int(0.025 * source_rate)
    envelope = np.exp(-np.linspace(0.0, 6.0, clap_len, dtype=np.float32))
    clap = (rng.normal(0.0, 0.45, size=clap_len).astype(np.float32)) * envelope
    for onset_s in (1.8, 2.25):
        start = int(onset_s * source_rate)
        audio[start : start + clap_len] += clap

    resampler = StreamingResampler(source_rate, RATE)
    detector = ClapDetector(claps=2, sensitivity=1.0)
    fired = False
    for start in range(0, total_samples, 512):
        resampled = resampler.process(audio[start : start + 512])
        if resampled.size and detector.feed(resampled):
            fired = True

    assert fired is True
    assert detector.last_reason == "pattern complete"
