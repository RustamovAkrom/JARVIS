from __future__ import annotations

import numpy as np
import pytest

from core.clap import RATE, StreamingResampler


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
