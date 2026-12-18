# Machine Learning Workspace

This directory is reserved for offline AI/ML training pipelines, historical datasets, and serialized model artifacts for FrostFlow AI.

## Current Status

Live request-time demand aggregation, causal feature engineering, chronological validation, and `RandomForestRegressor` forecasting are currently implemented inside `backend/app/ml/`. No offline datasets or serialized model files are stored in this directory yet.

## Planned Subdirectories

- `data/`: Cleaned historical winter relief and weather datasets.
- `training/`: Feature engineering and scikit-learn / Pandas / NumPy offline training pipelines.
- `models/`: Serialized demand forecasting and urgency scoring model artifacts.
