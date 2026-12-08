from core.reconnect import next_backoff


def test_zero_from_intentional_reconnect_cannot_create_zero_delay_loop():
    assert next_backoff(0) == 6


def test_network_failures_back_off_exponentially_to_a_cap():
    delays = [3]
    for _ in range(5):
        delays.append(next_backoff(delays[-1]))

    assert delays == [3, 6, 12, 24, 48, 60]
    assert next_backoff(60) == 60


def test_invalid_previous_delay_uses_safe_base():
    assert next_backoff(None) == 6
    assert next_backoff("bad") == 6
