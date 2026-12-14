"""Bernstein basis polynomials used to blend the lattice control points.

There are two versions, bernstein is the simple pure python version, one t value at a time,
bernstein_array is the numpy version that does every t in one go (see notebooks/bernstien_poly.py).
"""

from math import comb

import numpy as np


def bernstein(degree: int, t: float) -> list[float]:
    """
    Evaluate all the Bernstein basis polynomials of a given degree at t.

    Parameters
    ----------
        degree : int
            the polynomial degree, for a lattice this is the number of control points - 1
        t : float
            parameter value in the range [0,1]

    Returns
    -------
        list[float]
            degree + 1 values where element i is C(degree, i) * (1-t)^(degree-i) * t^i
    """
    if degree < 0:
        raise ValueError(f"degree must be >= 0, got {degree}")
    # Vec3 components are numpy float32 and Vec3 * scalar only accepts a python float
    t = float(t)
    # python defines 0**0 as 1 so t=0 and t=1 need no special cases
    return [comb(degree, i) * (1.0 - t) ** (degree - i) * t**i for i in range(degree + 1)]


def bernstein_array(degree: int, t: np.ndarray) -> np.ndarray:
    """
    Evaluate all the Bernstein basis polynomials of a given degree for an array of t values.

    Parameters
    ----------
        degree : int
            the polynomial degree, for a lattice this is the number of control points - 1
        t : np.ndarray
            N parameter values in the range [0,1]

    Returns
    -------
        np.ndarray
            (N, degree + 1) array where row n is bernstein(degree, t[n])
    """
    if degree < 0:
        raise ValueError(f"degree must be >= 0, got {degree}")
    i = np.arange(degree + 1)
    binomial = np.array([comb(degree, k) for k in i], dtype=np.float64)
    # make t a column so it broadcasts against the row of i values giving an (N, degree+1) table
    t = np.asarray(t, dtype=np.float64).reshape(-1, 1)
    return binomial * (1.0 - t) ** (degree - i) * t**i
