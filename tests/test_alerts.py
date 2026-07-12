from src.alerts import CooldownGate


def test_cooldown_suppresses_no_action():
    gate = CooldownGate(cooldown_seconds=60)
    assert gate.should_fire("SYM", "NO_ACTION", now=0.0) is False


def test_cooldown_fires_once_then_suppresses_within_window():
    gate = CooldownGate(cooldown_seconds=60)
    assert gate.should_fire("SYM", "SELL_ETF_BUY_BASKET", now=0.0) is True
    assert gate.should_fire("SYM", "SELL_ETF_BUY_BASKET", now=30.0) is False


def test_cooldown_fires_again_after_window_elapses():
    gate = CooldownGate(cooldown_seconds=60)
    assert gate.should_fire("SYM", "SELL_ETF_BUY_BASKET", now=0.0) is True
    assert gate.should_fire("SYM", "SELL_ETF_BUY_BASKET", now=61.0) is True


def test_cooldown_is_independent_per_symbol_and_direction():
    gate = CooldownGate(cooldown_seconds=60)
    assert gate.should_fire("SYM_A", "SELL_ETF_BUY_BASKET", now=0.0) is True
    assert gate.should_fire("SYM_B", "SELL_ETF_BUY_BASKET", now=0.0) is True
    assert gate.should_fire("SYM_A", "BUY_ETF_SELL_BASKET", now=0.0) is True
