"""
Work order allocator for a small manufacturing line-stoppage triage tool.

Given a reported line stoppage, decide whether to create a new maintenance
work order, escalate an existing one, or suppress a duplicate -- based on
severity and current open-order load for that line.

This module is the pinned target for the test-plan benchmark: the same
function is used across a multi-turn Ask session (explain -> edge cases ->
mocks -> generate tests -> find gaps -> add tests) so we can score how much
of it self-hosted vs frontier models actually cover with generated tests.
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_OPEN_ORDERS_PER_LINE = 3
VALID_SEVERITIES = ("P1", "P2", "P3")


class InvalidSeverityError(ValueError):
    """Raised when an unsupported severity string is passed in."""


@dataclass
class WorkOrder:
    order_id: str
    line_id: str
    severity: str
    status: str  # "OPEN" | "ESCALATED" | "CLOSED"


def allocate_work_order(
    line_id: str,
    severity: str,
    open_orders: list[WorkOrder],
    *,
    next_id: str = "WO-NEW",
) -> dict:
    """Decide the allocation outcome for a new stoppage report.

    Rules:
    1. `severity` must be one of VALID_SEVERITIES, else raise
       InvalidSeverityError.
    2. If an OPEN order already exists for the same `line_id` with the
       same `severity`, suppress the duplicate: return
       {"action": "suppressed", "order_id": <existing id>}.
    3. If an OPEN order exists for the same `line_id` with a *lower*
       severity than the new report (P1 is highest, P3 is lowest), that
       existing order is escalated to the new severity:
       {"action": "escalated", "order_id": <existing id>, "new_severity": severity}.
    4. If the line already has MAX_OPEN_ORDERS_PER_LINE or more OPEN
       orders (and none of the above apply), refuse to create a new one
       unless the incoming severity is "P1", in which case it is created
       anyway (P1 always gets a ticket):
       - at capacity, non-P1: {"action": "rejected", "reason": "at_capacity"}
       - at capacity, P1: falls through to normal creation (rule 5)
    5. Otherwise, create a new OPEN work order for this line/severity:
       {"action": "created", "order_id": next_id, "severity": severity}.

    Edge cases callers should consider: empty `open_orders`, `line_id`
    with no existing orders, multiple existing orders at different
    severities for the same line (only the first matching rule applies,
    in the order listed above), and orders with status "CLOSED" or
    "ESCALATED" (these do NOT count toward capacity or duplicate/escalate
    checks -- only "OPEN" orders are considered).
    """
    if severity not in VALID_SEVERITIES:
        raise InvalidSeverityError(f"Unsupported severity: {severity!r}")

    line_open_orders = [
        o for o in open_orders if o.line_id == line_id and o.status == "OPEN"
    ]

    for order in line_open_orders:
        if order.severity == severity:
            return {"action": "suppressed", "order_id": order.order_id}

    severity_rank = {"P1": 0, "P2": 1, "P3": 2}
    for order in line_open_orders:
        if severity_rank[severity] < severity_rank[order.severity]:
            return {
                "action": "escalated",
                "order_id": order.order_id,
                "new_severity": severity,
            }

    if len(line_open_orders) >= MAX_OPEN_ORDERS_PER_LINE and severity != "P1":
        return {"action": "rejected", "reason": "at_capacity"}

    return {"action": "created", "order_id": next_id, "severity": severity}
