"""The two operations shown in the public finite-product example."""

import pytest
from sympy import Eq, FiniteSet, ProductSet, S


@pytest.mark.parametrize("operation", ["subset", "equality"])
def test_finite_product(operation):
    a = FiniteSet(1, 2)
    b = ProductSet(a, a)
    c = FiniteSet((1, 1), (1, 2), (2, 1), (2, 2))
    if operation == "subset":
        assert b.is_subset(c) is True
        assert c.is_subset(b) is True
    else:
        assert Eq(b, c).simplify() is S.true
