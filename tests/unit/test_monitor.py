from __future__ import annotations

import time

from pc_optimizer.services.monitor import Sampler


def test_sampler_returns_real_values() -> None:
    sampler = Sampler()
    first = sampler.sample()
    time.sleep(0.1)
    second = sampler.sample()
    assert 0 <= second.cpu_percent <= 100
    assert second.memory_total > 0
    assert 0 < second.memory_percent <= 100
    assert second.process_count > 0
    assert second.uptime_seconds > 0
    assert second.cpu_count >= 1
    assert first.disk_read_bps is None  # sem amostra anterior não há taxa
    for disk in second.disks:
        assert disk.total > 0 and 0 <= disk.percent <= 100
