"""The base class of every error Cerebro raises on purpose.

Each error is a small named class whose message is one lower-case line: it names the culprit and says what to do
next. A surface such as the CLI catches `CerebroError` and prints that line. Anything else is a bug.
"""

from __future__ import annotations

__all__ = ["ArgumentsRefused", "CerebroError", "Dropped"]


class CerebroError(Exception):
    """An error whose message is one line written for a person or an agent to act on."""

    commands: tuple[str, ...] = ()  # what its line says to run outside Cerebro, shown as a command at a terminal


class ArgumentsRefused(CerebroError, ValueError):
    """A call refused for what it was sent, which a different call may get answered: a context agent's tool that
    raises it gives the model the refusal as its reply, and the run goes on. An app's tool may raise it too."""


class Dropped(CerebroError):
    """A call cut off by a failure outside it, such as a lost connection, which the same call may get through when
    tried again. Its line says what failed, then how to try again, with the troubleshooting part of `docs_url`."""

    def __init__(self, what: str, docs_url: str):
        self.what, self.docs_url = what, docs_url
        super().__init__(self.retry("try again"))

    def retry(self, how: str) -> str:
        """The line, with `how` the way to try again."""
        return f"{self.what}: {how}" + (f", or see {self.docs_url}#troubleshooting" if self.docs_url else "")
