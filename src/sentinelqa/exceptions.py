"""Exception hierarchy. Callers can catch SentinelQAError for anything we raise."""
from __future__ import annotations


class SentinelQAError(Exception):
    """Base class for all SentinelQA errors."""


class ReportError(SentinelQAError):
    """Base class for problems with a test report."""


class ReportNotFoundError(ReportError):
    """The report file does not exist."""


class ReportParseError(ReportError):
    """The report exists but is unreadable, malformed or not JUnit XML."""


class RunnerError(SentinelQAError):
    """A test runner could not be started or did not produce usable output."""


class LLMError(SentinelQAError):
    """Base class for problems talking to, or understanding, the LLM."""


class LLMUnavailableError(LLMError):
    """The LLM could not be reached or refused the request.

    `retryable` is True for transient problems (network, 429, 5xx) and False for
    ones that will not fix themselves (missing/invalid key, bad request).
    """

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMResponseError(LLMError):
    """The LLM answered, but not with output that satisfies our JSON schema."""


class ToolInputError(SentinelQAError):
    """A tool was called with invalid arguments. The message is written for an AI agent to self-correct."""


class RunNotFoundError(ToolInputError):
    """The requested run (report file) does not exist."""


class UnknownTestError(ToolInputError):
    """The requested test id does not exist in the run."""
