"""Re-entrancy guard for screen actions."""

from typing import Set

from logger import get_logger


logger = get_logger(__name__)


class ActionGate:
    """Track actions already started on a screen so duplicate input is ignored."""

    def __init__(self):
        self._active: Set[str] = set()

    def is_blocked(self, action: str) -> bool:
        """Return True and log when ``action`` is already active."""
        if action in self._active:
            logger.debug("Ignoring repeated %s activation", action)
            return True
        return False

    def try_start(self, action: str) -> bool:
        """Claim ``action`` unless it is already active."""
        if self.is_blocked(action):
            return False
        self._active.add(action)
        return True

    def finish(self, action: str) -> None:
        """Release a previously claimed action."""
        self._active.discard(action)

    def is_active(self, action: str) -> bool:
        return action in self._active

    def reset(self) -> None:
        """Clear every claimed action, e.g. when a screen is entered again."""
        self._active.clear()


class ActionGateMixin:
    """Give a screen an ``actions`` gate that resets on every entry."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.actions = ActionGate()
        self.bind(on_pre_enter=self.reset_actions)

    def reset_actions(self, *_args):
        """Allow every action again for a fresh visit to the screen."""
        self.actions.reset()
