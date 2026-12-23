"""What differs between Windows, macOS and Linux.

New code asks here instead of testing for a system itself;
`tests/test_system_checks.py` holds the list of older checks, which may only
shrink. The package is not called `platform`: some files in `core/` are also run
as scripts, and would then import it instead of Python's own module.
"""

from core.system.capabilities import Capabilities, Capability, current, refresh

__all__ = ["Capabilities", "Capability", "current", "refresh"]
