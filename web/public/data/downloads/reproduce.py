"""Reproduce the published Lee Hyun-jung two-way probability with nothing but Python + numpy.

Download from the site (DATA LAB > DOWNLOAD):
    model_params.json      frozen v1.0 parameters (medians, clip bounds, scaler, coefficients, intercept)
    lee_latest_input.json  the published model inputs for the latest data date
Run:
    python reproduce.py model_params.json lee_latest_input.json

Steps (identical to the production model):
  1. clip each input to the training 1st-99th percentile
  2. replace missing inputs with the training median
  3. add the 9 interaction columns (products of clipped/imputed inputs)
  4. standardize: z = (x - mean) / scale
  5. logit = intercept + sum(coef * z);  p = 1 / (1 + exp(-logit))
The published value is max(season, 30-day, 7-day) probabilities (monotone consistency).
"""
import json
import math
import sys

import numpy as np


def predict(P, inputs):
    x = {}
    for k in P["features"]:
        v = inputs.get(k)
        v = float("nan") if v is None else float(v)
        if not math.isnan(v):
            v = min(max(v, P["clip_low"][k]), P["clip_high"][k])
        x[k] = P["median"][k] if math.isnan(v) else v
    for c in P["interactions"]:
        a, b = c.split("*")
        x[c] = x[a] * x[b]
    X = np.array([x[c] for c in P["columns"]])
    z = (X - np.array(P["scaler_mean"])) / np.array(P["scaler_scale"])
    logit = P["intercept"] + float(np.dot(np.array(P["coef"]), z))
    return 1 / (1 + math.exp(-logit)), logit


if __name__ == "__main__":
    params = json.load(open(sys.argv[1], encoding="utf-8"))
    data = json.load(open(sys.argv[2], encoding="utf-8"))
    p, logit = predict(params["twS"], data["features"])
    p30, _ = predict(params["tw30"], data["features"])
    print(f"data date {data['data_date']}  model {data['model_version']}")
    print(f"logit {logit:.6f}  season two-way probability (raw) {p:.6%}  30-day {p30:.6%}")
    print(f"published {data['published_twS']:.6%}  difference {abs(max(p, p30) - data['published_twS']):.2e}")
