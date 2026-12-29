"""Run-time stand-ins for Nagini's termination obligations."""
from .contracts import _true

MustTerminate = MustRelease = WaitLevel = Level = _true
