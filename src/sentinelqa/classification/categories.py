from __future__ import annotations

import enum


class FailureCategory(str, enum.Enum):
    ASSERTION = "ASSERTION"                        # expectation did not hold
    ENVIRONMENT = "ENVIRONMENT"                    # network, filesystem, permissions, resources
    DEPENDENCY = "DEPENDENCY"                      # missing/incompatible module or shared library
    TIMEOUT = "TIMEOUT"                            # test or operation exceeded a time limit
    APPLICATION_EXCEPTION = "APPLICATION_EXCEPTION"  # unhandled exception from the code under test
    CRASH = "CRASH"                                # native crash: segfault, abort, access violation
    UNKNOWN = "UNKNOWN"                            # no rule matched
