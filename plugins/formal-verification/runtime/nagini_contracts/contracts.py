"""Run-time stand-ins for the contract names Nagini reads statically.

Copy the nagini_contracts folder beside code that ships with Nagini contracts, so production does not
need the 80 MB verifier. Contracts do nothing, except that FV_CONTRACTS=check makes a false
precondition raise ContractError: useful in tests, where unproved callers meet proved code.
"""
import os

_CHECK = os.environ.get("FV_CONTRACTS") == "check"


class ContractError(AssertionError):
    pass


class _Unknown:
    """Stands for Result() and similar values that exist only in the proof; every operation is allowed."""

    def _same(self, *_a, **_k):
        return self

    def _true(self, *_a):
        return True

    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __floordiv__ = __rfloordiv__ = _same
    __truediv__ = __rtruediv__ = __mod__ = __rmod__ = __neg__ = __getitem__ = __call__ = __getattr__ = _same
    __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = __contains__ = __bool__ = _true
    __hash__ = object.__hash__

    def __len__(self):
        return 0

    def __iter__(self):
        return iter(())


class PSeq(_Unknown):
    def __class_getitem__(cls, _item):
        return cls


PSet = PMultiset = PByteSeq = PSeq


def Requires(expr=True):
    if _CHECK and not expr:
        raise ContractError("precondition is false")
    return True


def _true(*_args, **_kwargs):
    return True


def _unknown(*_args, **_kwargs):
    return _Unknown()


def _first(value=None, *_args, **_kwargs):
    return value


Ensures = Exsures = Invariant = Decreases = Assert = Refute = Forall = Forall2 = Forall3 = Exists = _true
Acc = Rd = Wildcard = MayCreate = MaySet = list_pred = set_pred = dict_pred = _true
Low = LowVal = LowEvent = LowExit = Fold = Unfold = _true
Result = ResultT = RaisedException = Previous = ToSeq = ToMS = _unknown
Old = Reveal = Pure = Opaque = Predicate = Inline = Ghost = _first


def Implies(p, q):
    return (not p) or bool(q)


def Unfolding(_predicate, expr):
    return expr
