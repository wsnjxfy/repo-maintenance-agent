"""Public iris example and a control for transformations that change values."""

import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import load_iris
from sklearn.feature_selection import SelectKBest, chi2
from sklearn.preprocessing import StandardScaler


@pytest.mark.parametrize("operation", ["selection", "scaling"])
def test_pandas_output(operation):
    if operation == "scaling":
        # Casting a numerical transform back to the original integers loses data.
        frame = pd.DataFrame({"n": [0, 1, 3]})
        expected = StandardScaler().fit_transform(frame)
        out = StandardScaler().set_output(transform="pandas").fit_transform(frame)
        np.testing.assert_allclose(out.to_numpy(), expected)
        return
    frame, y = load_iris(return_X_y=True, as_frame=True)
    frame = frame.astype({"petal width (cm)": np.float16, "petal length (cm)": np.float16})
    frame["cat"] = y.astype("category")
    selector = SelectKBest(chi2, k=2).set_output(transform="pandas")
    result = selector.fit_transform(frame, y)
    expected = frame.loc[:, selector.get_support()]
    assert set(expected.columns) == {"petal length (cm)", "cat"}
    assert result.dtypes.equals(expected.dtypes), (result.dtypes, expected.dtypes)
    pd.testing.assert_frame_equal(result, expected)
