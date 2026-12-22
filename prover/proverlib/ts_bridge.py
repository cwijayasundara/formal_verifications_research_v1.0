"""Bridge to the Node/TypeScript frontend that dumps the shared IR JSON."""

from proverlib.ir import Diagnostic


def parse_file(path: str, display_path: str | None = None):
    display = display_path if display_path is not None else path
    return [], [Diagnostic("frontend_error", "TypeScript frontend is not implemented yet", display, 1)]
