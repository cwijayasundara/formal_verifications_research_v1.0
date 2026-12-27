# Order and payment

Two services exchange messages: `order -> charge -> payment`, `payment -> charged -> order`, and `order -> refund -> payment` when a customer cancels.

**Invariant:** once nothing is left in flight, a cancelled order has no payment kept, a confirmed order has been paid for, and no order is stuck in between. At every moment, a customer is charged at most once and never refunded more than was captured.

Neither service can check this alone, because neither sees the other's state.

## Contracts of each service

| Order | Payment |
| --- | --- |
| O1: confirmed and cancelled are final | P1: at most one capture |
| O2: placing an order requests one charge | P2: never refund more than was captured |
| O3: cancelling a placed order requests one refund | P3: each capture is announced once |
| O4: a charged order is confirmed | P4: refunding a captured payment returns the money |

## What happens to them

- **Reordering:** any message in flight may arrive next.
- **Duplication:** up to two extra copies of messages.
- **Partial completion:** one crash, just after a handler's first commit. The message is then redelivered.
- **Cancellation:** the customer may press cancel up to twice.

## Result

| Defect | Local | Simulation | Exhaustive |
| --- | --- | --- | --- |
| X1: a refund that overtakes its charge is dropped | missed | caught | caught |
| X2: cancel commits, then publishes the refund separately | missed | caught | caught |
| X3: capture commits, then announces it separately | missed | caught | caught |
| X4: a late "charged" revives a cancelled order | caught | caught | caught |
| X5: a duplicate charge bills twice | caught | caught | caught |
| X6: a duplicate charge bills again after a refund | caught | caught | caught |

The local layer tries every sequence of up to five calls on each service. It still misses X1 to X3, where **both services meet every contract above and the system is wrong**:

- **X1 is a silent contract.** Payment says nothing about a refund with no payment to return. Order assumes that case is handled. Adding one clause would let the local layer catch it, but you have to think of the reordering first.
- **X2 and X3 are partial completion.** Each call behaves correctly unless the process dies between its two commits, and the local layer has no crashes.

The simulation runs 500 fixed seeds. X3 first failed at seed 107, so a run of 100 seeds would have missed it. The exhaustive search visits all 763 reachable states of the clean system and, for a defect, returns a shortest failing sequence. For X1:

```
place -> cancel -> send order -> send order -> deliver refund -> deliver charge -> send payment -> deliver charged
```

## Limits

- The services and defects are synthetic, small, and written for this demonstration by the same author as the checks. The counts do not predict detection rates elsewhere.
- The exhaustive layer runs the real Python handlers, not a separate model, but only for one order and within the fault budgets above. It is a bounded check, not a proof for any number of faults.
- Messages are eventually delivered. Permanent loss, timeouts, partial refunds and declined payments are not modelled.
- `Store.commit` is assumed to be atomic, and the outbox to be in the same store as the state.

## Files

- `services.py`: the two services
- `system.py`: network, faults, invariant, random simulation and exhaustive search
- `test_local.py`, `test_simulation.py`, `test_exhaustive.py`: one file per layer
- `scenario.json`: layers and seeded defects
- `results.json`: generated; includes the failing sequence for every catch
