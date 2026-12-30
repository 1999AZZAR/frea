"""Aggregate provider measurements without guessing prices or storing messages."""

from dataclasses import dataclass
from math import isfinite


@dataclass
class Usage:
    calls: int = 0
    measured: int = 0
    priced: int = 0
    inputs: int = 0
    outputs: int = 0
    cost: float = 0.0

    def record(self, data):
        self.calls += 1

        def field(key):
            return data.get(key) if isinstance(data, dict) else getattr(data, key, None)

        incoming, outgoing = field("prompt_tokens"), field("completion_tokens")
        if all(type(x) is int and x >= 0 for x in (incoming, outgoing)):
            self.inputs += incoming
            self.outputs += outgoing
            self.measured += 1
        cost = field("cost")
        if type(cost) in (float, int) and cost >= 0 and isfinite(cost):
            self.priced += 1
            self.cost += cost

    def summary(self):
        tokens = (
            f"{self.inputs:,} in · {self.outputs:,} out"
            if self.measured
            else "unavailable"
        )
        price = f"${self.cost:.6f}" if self.priced else "unavailable"
        return (
            f"Tokens   {tokens}   ({self.measured}/{self.calls} responses)\n"
            f"Cost     {price}   ({self.priced}/{self.calls} responses)\n"
            "Native provider totals since launch. Excludes external CLIs and sub-agents."
        )
