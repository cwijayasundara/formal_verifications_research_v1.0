"""Each service alone, against its own contract, for every short call sequence.

The contracts are in README.md. Nothing here knows about the other service.
"""
import itertools
import unittest

from services import OrderRow, OrderService, PaymentRow, PaymentService, Store

MAX_CALLS = 5


class LocalContracts(unittest.TestCase):
    def require(self, condition, contract, calls):
        if not condition:
            self.fail(f"VIOLATION: {contract} | " + " -> ".join(calls))

    def sequences(self, names):
        for length in range(1, MAX_CALLS + 1):
            yield from itertools.product(names, repeat=length)

    def test_order_service(self):
        for calls in self.sequences(("place", "cancel", "on_charged")):
            service = OrderService(Store(OrderRow()))
            for call in calls:
                before = service.store.row
                getattr(service, call)()
                after = service.store.row
                if before.status in ("confirmed", "cancelled"):
                    self.require(after == before, "O1 final states are final", calls)
                if before.status == "none" and call == "place":
                    self.require(
                        after == OrderRow("placed", ("charge",)),
                        "O2 placing an order requests one charge", calls)
                if before.status == "placed" and call == "cancel":
                    self.require(
                        after == OrderRow("cancelled", before.outbox + ("refund",)),
                        "O3 cancelling a placed order requests one refund", calls)
                if before.status == "placed" and call == "on_charged":
                    self.require(
                        after.status == "confirmed",
                        "O4 a charged order is confirmed", calls)

    def test_payment_service(self):
        for calls in self.sequences(("on_charge", "on_refund")):
            service = PaymentService(Store(PaymentRow()))
            for call in calls:
                before = service.store.row
                getattr(service, call)()
                after = service.store.row
                self.require(after.captures <= 1, "P1 at most one capture", calls)
                self.require(
                    after.refunds <= after.captures,
                    "P2 never refund more than was captured", calls)
                self.require(
                    after.outbox.count("charged") == after.captures,
                    "P3 each capture is announced once", calls)
                if before.status == "captured" and call == "on_refund":
                    self.require(
                        after.refunds == after.captures,
                        "P4 refunding a captured payment returns the money", calls)


if __name__ == "__main__":
    unittest.main()
