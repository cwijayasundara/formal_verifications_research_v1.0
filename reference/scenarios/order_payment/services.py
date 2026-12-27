"""Order and payment services that talk only through messages.

Each service keeps one durable row. `Store.commit` is the only way to change it,
so a commit is the unit that either survives a crash or never happened. Outgoing
messages go into an outbox column in that same row.
"""
from __future__ import annotations

from dataclasses import dataclass, replace


class Crash(Exception):
    """The process died just after a commit."""


@dataclass(frozen=True)
class OrderRow:
    status: str = "none"  # none, placed, confirmed, cancelled
    outbox: tuple[str, ...] = ()


@dataclass(frozen=True)
class PaymentRow:
    status: str = "none"  # none, captured, refunded, voided
    captures: int = 0
    refunds: int = 0
    outbox: tuple[str, ...] = ()


class Store:
    def __init__(self, row, crash_after_first_commit: bool = False):
        self.row = row
        self._crash = crash_after_first_commit

    def commit(self, send: tuple[str, ...] = (), **changes) -> None:
        self.row = replace(self.row, outbox=self.row.outbox + send, **changes)
        if self._crash:
            raise Crash


class OrderService:
    def __init__(self, store: Store):
        self.store = store

    def place(self) -> None:
        if self.store.row.status == "none":
            self.store.commit(status="placed", send=("charge",))

    def cancel(self) -> None:
        if self.store.row.status == "placed":
            self.store.commit(status="cancelled", send=("refund",))

    def on_charged(self) -> None:
        if self.store.row.status == "placed":
            self.store.commit(status="confirmed")


class PaymentService:
    def __init__(self, store: Store):
        self.store = store

    def on_charge(self) -> None:
        row = self.store.row
        if row.status == "none":
            self.store.commit(
                status="captured", captures=row.captures + 1, send=("charged",)
            )

    def on_refund(self) -> None:
        row = self.store.row
        if row.status == "captured":
            self.store.commit(status="refunded", refunds=row.refunds + 1)
        elif row.status == "none":
            # The refund overtook the charge. Remember it, so the charge is refused.
            self.store.commit(status="voided")
