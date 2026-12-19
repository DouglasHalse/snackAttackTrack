"""Tests for the per-screen action re-entrancy gate."""

import logging

from widgets.actionGate import ActionGate


def test_action_gate_blocks_repeated_start_until_finished(caplog):
    gate = ActionGate()

    assert gate.try_start("confirm") is True
    with caplog.at_level(logging.DEBUG, logger="widgets.actionGate"):
        assert gate.try_start("confirm") is False

    assert gate.is_active("confirm") is True
    assert "Ignoring repeated confirm activation" in caplog.messages

    gate.finish("confirm")
    assert gate.is_active("confirm") is False
    assert gate.try_start("confirm") is True


def test_action_gate_reset_clears_every_action():
    gate = ActionGate()
    assert gate.try_start("confirm") is True
    assert gate.try_start("remove") is True

    gate.reset()

    assert gate.is_active("confirm") is False
    assert gate.is_active("remove") is False
    assert gate.try_start("confirm") is True


def test_action_gate_actions_are_independent():
    gate = ActionGate()
    assert gate.try_start("empty-cart") is True

    assert gate.is_blocked("empty-cart") is True
    assert gate.is_blocked("purchase") is False
    assert gate.try_start("purchase") is True
