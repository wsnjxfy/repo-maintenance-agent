"""Generate column permutations and compare to positional selection and a numeric control."""

import warnings

import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import load_iris
from sklearn.feature_selection import SelectKBest, chi2
from sklearn.preprocessing import StandardScaler


@pytest.mark.parametrize("width,reverse", [(n, rev) for n in (0, *PUBLIC_SEED) for rev in (False, True)])
def test_generated(width, reverse):
    frame, y = load_iris(return_X_y=True, as_frame=True)
    frame = frame.astype({frame.columns[-2]: np.float16})
    frame["label"] = y.astype("category")
    if reverse:
        frame = frame.iloc[:, ::-1]
    frame.index = pd.RangeIndex(10, 10 + len(frame))
    op = SelectKBest(chi2, k=width).set_output(transform="pandas")
    if width == 0:
        # A change in the requested container must preserve the empty-mask warning.
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            selected = op.fit_transform(frame, y)
        assert sum("No features" in str(w.message) for w in seen) == 1
    else:
        selected = op.fit_transform(frame, y)
    expected = frame.iloc[:, op.get_support(indices=True)]
    pd.testing.assert_frame_equal(selected, expected)
    numbers = frame.drop(columns=["label"])
    control = StandardScaler().fit_transform(numbers)
    out = StandardScaler().set_output(transform="pandas").fit_transform(numbers)
    np.testing.assert_allclose(out.to_numpy(), control)

