"""No-op runtime decorators for Python functions carrying verified-subset contracts.

The prover parses the decorator string arguments directly from the AST; these
decorators exist so verified-subset modules can still be imported and executed
by ordinary Python tests (the program must still be run).
"""


def requires(*exprs: str):
    def decorator(fn):
        existing = list(getattr(fn, "__prover_requires__", []))
        existing.extend(exprs)
        fn.__prover_requires__ = existing
        return fn

    return decorator


def ensures(*exprs: str):
    def decorator(fn):
        existing = list(getattr(fn, "__prover_ensures__", []))
        existing.extend(exprs)
        fn.__prover_ensures__ = existing
        return fn

    return decorator
