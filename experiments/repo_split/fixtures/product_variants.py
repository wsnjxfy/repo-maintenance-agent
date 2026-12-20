"""Small independent oracles derived from the public pair of distinct integers."""

from itertools import product

import pytest
from sympy import Eq, FiniteSet, Interval, ProductSet, Range, S, Symbol


def examples(values):
    for reverse in (False, True):
        for kind in ("representation", "capacity", "restore", "deferred", "collapse",
                     "outside", "range", "shape", "extra"):
            yield kind, reverse


@pytest.mark.parametrize("kind,reverse", list(examples(PUBLIC_SEED)))
def test_generated(kind, reverse):
    a, b = PUBLIC_SEED
    outside = max(a, b) + 1
    x = Symbol("z")
    base = FiniteSet(a, b)
    points = set(product(PUBLIC_SEED, repeat=2))
    right = FiniteSet(*sorted(points))
    left = ProductSet(FiniteSet(a, x), base)

    if kind == "deferred":
        # Separate the consumer of an unresolved equality from product dispatch.
        one, two = FiniteSet(x), FiniteSet(a)
        eq = Eq(two, one) if reverse else Eq(one, two)
        simplified = eq.simplify()
        assert simplified.subs(x, a).simplify() is S.true, "same kind: equality lost after substitution"
        assert simplified.subs(x, b).simplify() is S.false, "same kind: inequality lost after substitution"
        return
    if kind == "representation":
        # An alternative finite representation should make the same predictions
        # about a third domain as its explicit set of points. Use a public peer
        # from the existing comparison dispatch table as the control.
        left = ProductSet(base, base)
        peer = Interval(min(a, b), max(a, b))
        assert left.is_finite_set is True and peer.is_finite_set is False
        expected = Eq(peer, right) if reverse else Eq(right, peer)
        assert expected is S.false
        actual = Eq(peer, left) if reverse else Eq(left, peer)
        assert actual is expected, "finite representation changed comparison with Interval"
        return
    if kind == "range":
        # Same two elements, represented without listing the first factor.
        left = ProductSet(Range(a, b + (b-a), b-a), base)
    elif kind == "shape":
        # An unknown coordinate cannot turn a triple into a pair.
        right = FiniteSet((x, a, b))
    elif kind == "capacity":
        # At most two tuples on the left versus four distinct known tuples.
        left = ProductSet(FiniteSet(x), base)
    elif kind == "extra":
        left = ProductSet(base, base)
        right = FiniteSet(*sorted(points), (outside, a))

    lhs, rhs = (right, left) if reverse else (left, right)
    equation = Eq(lhs, rhs)
    if kind in ("capacity", "shape", "extra"):
        assert equation is S.false, f"{kind}: a proven mismatch should be false before simplify"
        if kind == "extra":
            assert left.is_subset(right) is True
            assert right.is_subset(left) is False
        return
    if kind == "range":
        assert equation is S.true
        assert left.rewrite(FiniteSet) == right
        assert left.is_subset(right) is True
        return

    value = {"restore": b, "collapse": a, "outside": outside}[kind]
    actual = set(product((a, value), PUBLIC_SEED))
    expected = S.true if actual == points else S.false
    assert equation.subs(x, value).simplify() is expected, (
        f"{kind}: substitute {x}={value} before simplify, initial equation {equation}, expected {expected}")
    assert equation.simplify().subs(x, value).simplify() is expected, (
        f"{kind}: simplify before substituting {x}={value} must preserve {expected}")
    concrete = left.subs(x, value)
    assert concrete.is_subset(right) is (actual <= points)
    assert right.is_subset(concrete) is (points <= actual)
    assert concrete.rewrite(FiniteSet) == FiniteSet(*sorted(actual))
