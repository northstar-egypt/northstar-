"""Which scouts judge players well, from what they wrote down and what became of the players.

Reads only what the platform keeps (decision 0016): each scout's match ratings and decisions on a
player, the player's position group, and, once it is known, whether the player turned
professional. Never the simulated scouts' hidden values. Graded by ml/run_scout_eval.py; results in
ml/README.md, "Scouts' track records".

The question it asks of a scout
-------------------------------
Not "how many of his signings made it". That rewards a scout who is sent where the good players
are, and one who signs three players and gets lucky. It asks: **among the players this scout saw,
did the ones he rated higher turn professional more often?** What follows:

- ratings are standardised within the scout, so marking everybody up changes nothing;
- each scout (and position group) has its own base rate, so a strong round changes nothing;
- players whose outcome nobody knows, most of the ones a scout dropped, still set his rating scale
  and count for nothing else;
- NorthStar's own picks can be marked in exactly the same way (`Judgement.rating` is its score).

The model
---------
For scout i judging a player of position group g, with x the standardised rating:

    logit P(turns professional) = a_ig + b_ig * x

    b_ig ~ N(b_i, tau_group)    how well he reads this group, around how well he reads anyone
    b_i  ~ N(mu, tau_scout)     how well he reads anyone, around all scouts
    a_ig ~ N(alpha, tau_base)   the base rate where he was sent

b_i is the scout's eye. With few decisions it stays near the average of all scouts, because the
data has not said otherwise yet, and its interval is wide. Everything is integrated on a grid, so
there is no sampling and the same input always gives the same answer. The five population values
are fitted to the scouts being judged (the marginal likelihood), with a weak prior on the spreads.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize

GROUPS = ("defender", "midfielder", "forward")
VERDICT_VALUE = {"drop": -1.0, "watch": 0.0, "sign": 1.0}
A_GRID = np.arange(-6.0, 1.01, 0.25)
B_GRID = np.arange(-1.5, 3.51, 0.1)
# How sure the method must be before it says anything about a scout.
SURE = 0.90
# The weak prior on the spreads: a half-normal with this scale, in log odds per standard deviation.
SPREAD_PRIOR = 0.5


@dataclass(frozen=True)
class Judgement:
    """One scout's view of one player, and what became of the player."""

    group: str
    rating: float
    verdict: str
    # None when nobody knows, as for most players a scout dropped.
    turned_pro: bool | None


@dataclass
class ScoutEstimate:
    decisions: int
    eye: float
    low: float
    high: float
    # The chance that his eye is better than the average scout's.
    better_than_average: float
    # For each position group, the chance that it is the one he reads best.
    best_group: dict[str, float]

    @property
    def says(self) -> str | None:
        """What can be said about him yet: "better", "worse", or None when it is too early."""
        if self.better_than_average >= SURE:
            return "better"
        if self.better_than_average <= 1 - SURE:
            return "worse"
        return None


def _signal(judgements: list[Judgement], use: str) -> np.ndarray:
    """The scout's own scale: 0 for his average player, 1 for one spread above."""
    raw = np.array([j.rating if use == "rating" else VERDICT_VALUE[j.verdict] for j in judgements], dtype=float)
    sd = raw.std()
    return (raw - raw.mean()) / sd if sd > 1e-9 else np.zeros(len(raw))


def _normal(grid: np.ndarray, mean: float, sd: float) -> np.ndarray:
    w = np.exp(-0.5 * ((grid - mean) / sd) ** 2)
    return w / w.sum()


def _cell_likelihood(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """log P(outcomes | a, b) on the grid, [a, b]. Equal ratings are counted together."""
    values, index = np.unique(x, return_inverse=True)
    n, pros = np.bincount(index), np.bincount(index, weights=y)
    t = A_GRID[:, None, None] + B_GRID[None, :, None] * values
    return (pros * t - n * np.logaddexp(0.0, t)).sum(axis=2)


class _Fit:
    """The likelihoods, worked out once: `like` is [scout, group, a, b], each scaled to a top of 1.
    A group a scout never judged is all ones, which says nothing."""

    def __init__(self, scouts: dict[str, list[Judgement]], use: str) -> None:
        self.ids = list(scouts)
        self.like = np.ones((len(scouts), len(GROUPS), len(A_GRID), len(B_GRID)))
        self.top = np.zeros(len(scouts))
        for i, judgements in enumerate(scouts.values()):
            x = _signal(judgements, use)
            known = np.array([j.turned_pro is not None for j in judgements], dtype=bool)
            y = np.array([bool(j.turned_pro) for j in judgements], dtype=float)
            group = np.array([j.group if k else None for j, k in zip(judgements, known)])
            for k, g in enumerate(GROUPS):
                if (group == g).any():
                    ll = _cell_likelihood(x[group == g], y[group == g])
                    self.top[i] += ll.max()
                    self.like[i, k] = np.exp(ll - ll.max())

    def group_given_scout(self, tau_group: float) -> np.ndarray:
        """P(b_ig | b_i), [b_i, b_ig]."""
        w = np.exp(-0.5 * ((B_GRID[None, :] - B_GRID[:, None]) / tau_group) ** 2)
        return w / w.sum(axis=1, keepdims=True)

    def scout_terms(self, p: tuple) -> tuple[np.ndarray, np.ndarray]:
        """log P(outcomes | b_i), [scout, b_i], and each group's own likelihood, [scout, group, b_ig]."""
        alpha, tau_base, _, _, tau_group = p
        own = np.tensordot(self.like, _normal(A_GRID, alpha, tau_base), axes=([2], [0]))
        by_scout = own @ self.group_given_scout(tau_group).T
        return np.log(by_scout + 1e-300).sum(axis=1) + self.top[:, None], own

    def population(self) -> tuple:
        def loss(v: np.ndarray) -> float:
            p = (v[0], np.exp(v[1]), v[2], np.exp(v[3]), np.exp(v[4]))
            terms, _ = self.scout_terms(p)
            top = terms.max(axis=1, keepdims=True)
            total = float((top[:, 0] + np.log(np.exp(terms - top) @ _normal(B_GRID, p[2], p[3]) + 1e-300)).sum())
            # The log spreads are what is searched, so the Jacobian (+v) keeps the prior a density
            # on the spreads themselves, and keeps them off zero.
            for k in (1, 3, 4):
                total += v[k] - 0.5 * (np.exp(v[k]) / SPREAD_PRIOR) ** 2
            return -total

        bounds = [(-4, -0.5), (np.log(0.05), np.log(1.5)), (-0.5, 2.0), (np.log(0.05), np.log(1.5)),
                  (np.log(0.05), np.log(1.5))]
        v = minimize(loss, np.array([-2.2, np.log(0.3), 0.4, np.log(0.3), np.log(0.2)]),
                     method="L-BFGS-B", bounds=bounds, options={"maxiter": 60}).x
        return (float(v[0]), float(np.exp(v[1])), float(v[2]), float(np.exp(v[3])), float(np.exp(v[4])))


def estimate(scouts: dict[str, list[Judgement]], use: str = "rating",
             population: tuple | None = None) -> tuple[dict[str, ScoutEstimate], tuple]:
    """Every scout's eye, and the population values they were read against. Pass `population` to
    mark one more judge (NorthStar) against scouts already fitted, without moving them."""
    fit = _Fit(scouts, use)
    p = population or fit.population()
    prior = _normal(B_GRID, p[2], p[3])
    step = fit.group_given_scout(p[4])
    terms, groups = fit.scout_terms(p)
    out = {}
    for sid, like, own, judgements in zip(fit.ids, terms, groups, scouts.values()):
        post = prior * np.exp(like - like.max())
        post /= post.sum()
        cdf = np.cumsum(post)
        out[sid] = ScoutEstimate(
            decisions=len(judgements),
            eye=float(post @ B_GRID),
            low=float(B_GRID[min(len(B_GRID) - 1, np.searchsorted(cdf, 0.1))]),
            high=float(B_GRID[min(len(B_GRID) - 1, np.searchsorted(cdf, 0.9))]),
            better_than_average=float(post[B_GRID > p[2]].sum()),
            best_group=_best_group(post, step, own),
        )
    return out, p


def _best_group(post: np.ndarray, step: np.ndarray, own: np.ndarray) -> dict[str, float]:
    """P(this group's b is the largest of the three). Given b_i the groups are independent, so it is
    a sum over b_i. A group he never judged keeps the prior around his own eye."""
    cells = step[None] * own[:, None, :]  # [group, b_i, b_ig]
    cells /= cells.sum(axis=2, keepdims=True)
    # Half of a tie on the grid's own step counts as below.
    below = np.cumsum(cells, axis=2) - 0.5 * cells
    out = {}
    for k, g in enumerate(GROUPS):
        others = np.prod([below[m] for m in range(len(GROUPS)) if m != k], axis=0)
        out[g] = float(post @ (cells[k] * others).sum(axis=1))
    total = sum(out.values())
    return {g: v / total for g, v in out.items()}


# --- What it is compared with: the counts anybody would make. Higher is better, None is "no data".


def signings_made_it(judgements: list[Judgement]) -> float | None:
    """The share of his signings who turned professional."""
    signed = [j.turned_pro for j in judgements if j.verdict == "sign" and j.turned_pro is not None]
    return sum(signed) / len(signed) if signed else None


def decisions_right(judgements: list[Judgement]) -> float | None:
    """The share of signings who made it and drops who did not, counted together."""
    made = [(j.verdict == "sign") == j.turned_pro for j in judgements if j.verdict != "watch" and j.turned_pro is not None]
    return sum(made) / len(made) if made else None


def raw_ranking(judgements: list[Judgement]) -> float | None:
    """How often a player who turned professional was rated above one who did not (AUC), with no
    allowance for how few there were."""
    pros = np.array([j.rating for j in judgements if j.turned_pro is True])
    rest = np.array([j.rating for j in judgements if j.turned_pro is False])
    if not len(pros) or not len(rest):
        return None
    gap = pros[:, None] - rest[None, :]
    return float((gap > 0).mean() + 0.5 * (gap == 0).mean())
