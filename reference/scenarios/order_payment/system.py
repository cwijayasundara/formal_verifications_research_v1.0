"""Both services joined by an unreliable network, as one explorable state machine.

`actions` lists everything that could happen next and `apply` does one of them, so
the random simulation and the exhaustive search run exactly the same code.
"""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, replace

from services import Crash, OrderRow, OrderService, PaymentRow, PaymentService, Store


@dataclass(frozen=True)
class State:
    order: OrderRow = OrderRow()
    payment: PaymentRow = PaymentRow()
    # Messages in flight. Any of them may arrive next, so reordering is built in.
    network: tuple[str, ...] = ()
    # Remaining budgets. They keep the search finite.
    cancels: int = 2
    duplicates: int = 2
    crashes: int = 1


@dataclass(frozen=True)
class Action:
    kind: str  # place, cancel, send, deliver, duplicate
    target: str = ""  # a service for send, a message for deliver and duplicate
    crash: bool = False

    def __str__(self) -> str:
        text = f"{self.kind} {self.target}".strip()
        return f"{text} (crash after first commit)" if self.crash else text


def actions(state: State) -> list[Action]:
    handled = []
    if state.order.status == "none":
        handled.append(Action("place"))
    elif state.cancels:
        handled.append(Action("cancel"))
    messages = sorted(set(state.network))
    handled += [Action("deliver", message) for message in messages]

    result = list(handled)
    if state.crashes:
        result += [replace(action, crash=True) for action in handled]
    if state.duplicates:
        result += [Action("duplicate", message) for message in messages]
    if state.order.outbox:
        result.append(Action("send", "order"))
    if state.payment.outbox:
        result.append(Action("send", "payment"))
    return result


def _without(network: tuple[str, ...], message: str) -> tuple[str, ...]:
    index = network.index(message)
    return network[:index] + network[index + 1 :]


def apply(state: State, action: Action) -> State:
    if action.kind == "send":
        row = getattr(state, action.target)
        network = tuple(sorted(state.network + row.outbox[:1]))
        return replace(
            state, network=network, **{action.target: replace(row, outbox=row.outbox[1:])}
        )
    if action.kind == "duplicate":
        network = tuple(sorted(state.network + (action.target,)))
        return replace(state, network=network, duplicates=state.duplicates - 1)

    order = OrderService(Store(state.order, action.crash))
    payment = PaymentService(Store(state.payment, action.crash))
    handler = {
        "place": order.place,
        "cancel": order.cancel,
        "charge": payment.on_charge,
        "refund": payment.on_refund,
        "charged": order.on_charged,
    }[action.target or action.kind]
    try:
        handler()
    except Crash:
        pass

    # A crashed handler never acknowledged its message, so it will be redelivered.
    network = state.network
    if action.kind == "deliver" and not action.crash:
        network = _without(network, action.target)
    return replace(
        state,
        order=order.store.row,
        payment=payment.store.row,
        network=network,
        cancels=state.cancels - (action.kind == "cancel"),
        crashes=state.crashes - action.crash,
    )


def violation(state: State) -> str | None:
    """The system invariant. Returns what is broken, or None."""
    order, payment = state.order, state.payment
    if payment.captures > 1:
        return "customer charged more than once"
    if payment.refunds > payment.captures:
        return "refunded more than was captured"

    settled = not (order.outbox or payment.outbox or state.network)
    if not settled or order.status == "none":
        return None
    money_kept = payment.captures > payment.refunds
    if order.status == "cancelled" and money_kept:
        return "order cancelled but payment kept"
    if order.status == "confirmed" and not money_kept:
        return "order confirmed but not paid for"
    if order.status == "placed":
        return "order stuck: nothing in flight can confirm or cancel it"
    return None


def simulate(seed: int) -> tuple[str | None, list[Action]]:
    """One random run. The budgets guarantee that it ends."""
    rng = random.Random(seed)
    state, trace = State(), []
    while choices := actions(state):
        action = rng.choice(choices)
        state = apply(state, action)
        trace.append(action)
        if problem := violation(state):
            return problem, trace
    return None, trace


def explore() -> tuple[str | None, list[Action], set[State]]:
    """Visit every reachable state, breadth first, so a failing trace is a shortest one."""
    start = State()
    parent: dict[State, tuple[State, Action] | None] = {start: None}
    queue = deque([start])
    while queue:
        state = queue.popleft()
        if problem := violation(state):
            trace = []
            while step := parent[state]:
                state, action = step
                trace.append(action)
            return problem, trace[::-1], set(parent)
        for action in actions(state):
            following = apply(state, action)
            if following not in parent:
                parent[following] = (state, action)
                queue.append(following)
    return None, [], set(parent)


def describe(problem: str, trace: list[Action]) -> str:
    return f"VIOLATION: {problem} | " + " -> ".join(map(str, trace))
