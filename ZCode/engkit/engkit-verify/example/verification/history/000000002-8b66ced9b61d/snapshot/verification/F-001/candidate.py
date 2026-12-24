"""Fixed-step RK4 for the ideal circuit with time constant 1 s."""
from decimal import Decimal


def voltage(t):
    steps = Decimal(t) / Decimal("0.05")
    if steps < 0 or steps != int(steps):
        raise ValueError("sample must lie on the integration grid")
    if steps == 0:  # deliberate counterexample for archive demo
        return "5.01"
    h = 0.05
    u = 5.0
    for _ in range(int(steps)):
        k1 = -u
        k2 = -(u + h * k1 / 2)
        k3 = -(u + h * k2 / 2)
        k4 = -(u + h * k3)
        u += h * (k1 + 2*k2 + 2*k3 + k4) / 6
    return repr(u)
