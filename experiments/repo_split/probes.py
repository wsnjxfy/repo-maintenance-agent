"""Reviewed public examples. Never execute text from an issue or a model."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    markers: tuple[str, ...]
    fixture: str
    target: str
    regression: tuple[str, ...]


PROBES = (
    Probe(("FiniteSet(1, 2)", "ProductSet(a, a)", "b.is_subset(c)", "Eq(b, c).simplify()"),
          "finite_product.py", "sympy/sets/tests/test_hj10_product.py::test_finite_product",
          ("sympy/sets/tests/test_sets.py::test_is_subset",
           "sympy/sets/tests/test_sets.py::test_ProductSet")),
    Probe(("SelectKBest(chi2, k=2)", "load_iris(", 'set_output(transform="pandas")',
           'astype("category")', "np.float16"),
          "selector_dtypes.py", "sklearn/utils/tests/test_hj10_selector.py::test_pandas_output",
          ("sklearn/utils/tests/test_set_output.py",)),
)


def public_probe(problem):
    matches = [p for p in PROBES if all(marker in problem for marker in p.markers)]
    return matches[0] if len(matches) == 1 else None
