"""Reviewed public examples. Never execute text from an issue or a model."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    markers: tuple[str, ...]
    fixture: str
    target: str
    regression: tuple[str, ...]
    generator: str


PROBES = (
    Probe(("FiniteSet(1, 2)", "ProductSet(a, a)", "b.is_subset(c)", "Eq(b, c).simplify()"),
          "finite_product.py", "sympy/sets/tests/test_hj10_product.py::test_finite_product",
          ("sympy/sets/tests/test_sets.py::test_is_subset",
           "sympy/sets/tests/test_sets.py::test_ProductSet"), "product_variants.py"),
    Probe(("SelectKBest(chi2, k=2)", "load_iris(", 'set_output(transform="pandas")',
           'astype("category")', "np.float16"),
          "selector_dtypes.py", "sklearn/utils/tests/test_hj10_selector.py::test_pandas_output",
          ("sklearn/utils/tests/test_set_output.py",), "selector_variants.py"),
)


def public_probe(problem):
    matches = [p for p in PROBES if all(marker in problem for marker in p.markers)]
    return matches[0] if len(matches) == 1 else None


def public_seed(probe, problem):
    """Only decimal literals from the matching public example may enter a template."""
    if probe not in PROBES or public_probe(problem) != probe:
        return None
    if probe.generator == "product_variants.py":
        matches = re.findall(r"\bFiniteSet\(([0-9]{1,3}),\s*([0-9]{1,3})\)", problem)
        if len(matches) == 1:
            a, b = map(int, matches[0])
            if a != b:
                return a, b
    if probe.generator == "selector_variants.py":
        widths = re.findall(r"\bSelectKBest\(chi2,\s*k=([1-4])\)", problem)
        if len(widths) == 1:
            k = int(widths[0])
            return tuple(sorted({1, k, k + 1}))
    return None
