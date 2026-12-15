# ORTHRUS risk model

How `orthrus scan` and `orthrus risk` score an agent. The formula is BUILD_PROMPT §6. ADR-0029 justifies the coefficients and says where each input comes from. The coefficients are policy data in `policy/risk/weights.yaml`; this page explains them but does not restate their values as authoritative, because the policy file is.

The score is a **ranking aid built from static evidence**. It does not measure harm, and its inputs have not yet been checked against labels (ADR-0029 O8).

## Symbols

| Symbol | Meaning | Where it comes from |
|---|---|---|
| $C$ | The permission classes: `exec` (shell or code execution), `fs_write` (file writes), `net` (outbound network), `secrets` (secret access), `msg` (email or messaging), `pay` (payments), `cloud` (cloud control plane) | §6 |
| $x_c \in \{0, \tfrac12, 1\}$ | Evidence that the agent holds class $c$: none, possible, confirmed. The strongest over all the agent's tools. | `policy/risk/permission_taxonomy.yaml` (ADR-0029 O4) |
| $w_c \in (0, 1]$ | Severity weight of class $c$ | `policy/risk/weights.yaml` (ADR-0029 O1) |
| $B \in [0, 1]$ | Permission breadth: a noisy-OR across classes | computed |
| $A \in \{\tfrac14, \tfrac12, 1\}$ | Autonomy: interactive, triggered, continuous | the detector (ADR-0010) |
| $H \in \{0, 1\}$ | 1 if every high-impact class the agent holds (`exec`, `secrets`, `msg`, `pay`, `cloud`) is held only by tools behind an approval gate; 1 when it holds none | `policy/risk/hitl.yaml` (ADR-0029 O5) |
| $O \in \{0, 1\}$ | 1 if CODEOWNERS names an owner for the agent's first location | ADR-0029 O6 |
| $\eta \in [0, 1)$ | Approval-gate damping | `policy/risk/weights.yaml` |
| $\omega \ge 0$ | Penalty for an agent with no owner | `policy/risk/weights.yaml` |
| $R \in [0, 100]$ | The risk score | computed |

**Bands:** low below the medium threshold, medium below high, high below critical, critical at or above it. The thresholds are in `policy/risk/weights.yaml`. The band comes from the exact score, not the rounded one.

## Math

$$
B = 1 - \prod_{c \in C} \left(1 - w_c\, x_c\right)
$$

$$
R = 100 \cdot \min\!\Big(1,\; B \cdot A \cdot (1 - \eta H) \cdot \big(1 + \omega\,(1 - O)\big)\Big)
$$

## Code

`src/orthrus/risk/score.py`, with exact fractions so every machine writes the same bytes:

```python
from fractions import Fraction as F

def breadth(x: dict[str, F], w: dict[str, F]) -> F:
    prod = F(1)
    for c in sorted(w):                      # deterministic order
        prod *= F(1) - w[c] * x.get(c, F(0))
    return F(1) - prod

def risk(x, w, a: F, h: int, o: int, eta: F, omega: F) -> F:
    raw = breadth(x, w) * a * (F(1) - eta * h) * (F(1) + omega * (1 - o))
    return F(100) * min(F(1), raw)
```

**Serialisation.** The score is written with one decimal place, rounded half to even, for example `"31.2"` for $31.25$. `orthrus risk` also writes the exact fraction and every factor.

## Properties (tested)

Hypothesis tests in `tests/property/test_risk_props.py` (S9):
- raising any $x_c$ never lowers $R$;
- adding an approval gate never raises $R$, and below the cap it multiplies $R$ by exactly $1 - \eta$ (mutation M11 drops the gate term);
- resolving the owner never raises $R$;
- $0 \le R \le 100$;
- an agent with no permissions scores 0.

## What the score cannot see

- **Unclassified tools.** A tool that matches no taxonomy entry adds nothing. Examples: an unknown MCP server, a tool whose body is in another file, a dynamic tool list. `orthrus risk` reports `unclassified_tools` for each agent, so a low score with many unclassified tools reads as "unknown", not "safe".
- **Credentials.** Holding a credential is not counted as a permission. Credentials appear in playbooks instead.
- **Approval gates.** Gates are recognised only from the signatures in `policy/risk/hitl.yaml`. An approval step written by hand is not seen, so such an agent may score higher than it should.
- **Owners.** An owner listed in CODEOWNERS is "resolved". Whether that user or team exists, or has access, is not checked.
- **Runtime behaviour.** Nothing about what an agent actually did is used. Runtime discovery comes in Phase 10.
