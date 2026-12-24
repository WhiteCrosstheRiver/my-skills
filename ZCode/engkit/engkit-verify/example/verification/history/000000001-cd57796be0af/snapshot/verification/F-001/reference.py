"""Closed form for the fixed demonstration, with a 50-digit working precision."""
from decimal import Decimal, localcontext


def reference(t):
    with localcontext() as ctx:
        ctx.prec = 50
        return str(Decimal(5) * (-Decimal(t)).exp())
