# CityPulse project audit

Reviewed the local `main` working tree at commit `1c5cf4e`, including the existing working-tree edits. The review covered the Starlette API, browser frontend, traffic and crash model artifacts, raw data, and deployment configuration. The audit made no application code changes.

## Verification

| Check | Result |
| --- | --- |
| `python -m pytest -q -p no:cacheprovider` | **82 passed** in 153.38 seconds using the project virtual environment and bundled artifacts. |
| `ruff check backend tests run.py --no-cache` | **All checks passed.** |
| `python -m pip check` | The installed packages reported no broken requirements. |
| `python -m citypulse.fetch_data --verify-only` | All three local data files passed with the local checksum manifest present. |
| Targeted checks | Compared raw traffic observation times with the hourly grid and inspected results from the bundled models. Called the API locally through ASGI using real and temporary artifact directories. Ran the frontend JavaScript with simulated response ordering. |

The hosted Render deployment and Docker build were outside the verified scope. The availability finding is based on application code and deployment configuration.

## 1. Traffic readings arrive after the displayed forecast time

**Observed behavior.** Hourly preprocessing rounds each raw timestamp to the nearest hour and keeps the reading closest to that hour. A reading logged at 10:12 can become the 10:00 observation and then supply the current-hour lag for a forecast presented as made at 10:00.

**Evidence and impact.** In all **17,327 of 17,327 holdout forecasts**, the selected origin reading came after the displayed forecast origin. Across those forecasts, the raw origin and target observations were **35 to 85 minutes apart**, with a median of 60 minutes. The published accuracy and interval coverage therefore describe the rounded hourly grid. Quantifying performance at a strict, real-time one-hour cutoff requires a new evaluation.

**Suggested fix.** Preserve raw observation timestamps, enforce that every input was available by its forecast origin, and define the target relative to that origin. Retrain the traffic model and regenerate the holdout predictions, benchmark metrics, and interval coverage.

[Hourly preprocessing](../backend/citypulse/traffic_data.py#L45) · [Traffic features](../backend/citypulse/traffic_features.py#L28) · [Training and holdout setup](../backend/citypulse/train_traffic.py#L239)

## 2. Traffic replay explains a different forecast from the one it displays

**Observed behavior.** Historical replay displays the stored test prediction. It separately constructs a new feature row from prior test readings and uses that row to calculate the explanation. Missing hours can be compressed into consecutive hourly lags. With fewer than two prior readings, the code fills both slots with the persistence value.

**Evidence and impact.** The earliest replay point checked displayed a stored forecast of **38.65 minutes**. The forecast recomputed from its explanation inputs was **39.84 minutes**. The replay had no prior history to display, and its fill series contained two copies of a **42.0-minute** reading. The explanation can therefore describe factors that drove the reconstructed forecast while the dashboard shows a different result.

**Suggested fix.** Save the original model inputs or their per-prediction explanations with each replay record. Generate the displayed forecast and explanation from the same feature row, and preserve gaps when presenting recorded history or filling a custom forecast.

[Replay service](../backend/citypulse/service.py#L289) · [Traffic predictions export](../backend/citypulse/train_traffic.py#L383) · [Replay fill controls](../frontend/assets/js/pages/traffic.js#L774)

## 3. Crash triage explanations omit the calibration applied to the displayed score

**Observed behavior.** The fatal-risk score uses the sigmoid-calibrated classifier. The SHAP calculation uses each fold's underlying estimator and averages the contributions without applying the fold calibrators. The crash UI presents those contributions in percentage points beside the calibrated score.

**Evidence and impact.** The night highway crash preset produced **40.9%** from the uncalibrated fold estimators and **13.9%** from the calibrated classifier. Probability-space SHAP was available for each of the three underlying model types in the checked bundle. The mismatch comes from which model output the explanation uses.

**Suggested fix.** Explain the calibrated prediction function. If the interface retains the current contributions, label them explicitly as explanations of the underlying uncalibrated model output.

[Crash scoring](../backend/citypulse/predict.py#L215) · [SHAP implementation](../backend/citypulse/explain.py#L124) · [Crash UI percentage-point labels](../frontend/assets/js/pages/crash.js#L594)

## 4. Public inference can stall the single web worker

**Code finding.** The forecast and crash-score routes are asynchronous handlers that run synchronous prediction and SHAP work in the handler. The Docker startup command runs one web worker. At the application layer, these routes have no request-body size limit before JSON parsing or rate limit for inference calls.

**Impact.** Expensive inference work can delay other requests served by the same event loop. Unbounded request bodies and request frequency increase the availability risk. The review identified this from the implementation and did not measure hosted throughput or deployment-layer limits.

**Suggested fix.** Enforce a body-size limit before parsing, rate-limit the inference routes, and give model work a bounded execution pool outside the request event loop.

[Traffic forecast route](../backend/citypulse/api.py#L332) · [Crash-score route](../backend/citypulse/api.py#L449) · [Docker startup](../Dockerfile#L38) · [Starlette thread pool](https://starlette.dev/threadpool/) · [OWASP guidance on resource consumption](https://api-security.owasp.org/editions/2023/en/0xa4-unrestricted-resource-consumption/)

## 5. Deployment health checks pass when required artifacts are unavailable

**Observed behavior.** The health endpoint always responds with HTTP `200`. Its core readiness flags rely on the presence of artifact files and exclude the traffic profile. The configured Render health check uses this same endpoint, where a `2xx` or `3xx` response counts as successful.

**Evidence and impact.** With an empty artifact directory, `/api/v1/health` responded with `200` and `all_ready: false`. In a separate temporary fixture with an empty traffic model bundle and no traffic profile, health responded with `200` and `traffic_ready: true`, while the profile endpoint returned `503`. The deployment can appear ready while a feature is unavailable.

**Suggested fix.** Validate that required artifacts load and contain the expected model and data structures. Expose a readiness endpoint that returns `503` when required artifacts are unusable, and configure Render to use that endpoint.

[Health handler](../backend/citypulse/api.py#L106) · [Artifact readiness logic](../backend/citypulse/service.py#L83) · [Render configuration](../render.yaml#L8) · [Render health checks](https://render.com/docs/health-checks)

## 6. Replay errors on a timestamp with an explicit timezone

**Observed behavior.** Replay parses the requested timestamp as supplied. The stored timestamps have no timezone. If the requested hour does not match exactly, the endpoint subtracts the requested timestamp from stored readings to find the closest hour.

**Evidence and impact.** A valid Bangalore timestamp with the `+05:30` offset produced `TypeError: Cannot subtract tz-naive and tz-aware datetime-like objects` in the local ASGI check. An ordinary ISO 8601 representation of a replay hour can cause an unhandled server error.

**Suggested fix.** Define the timezone of the stored data, normalize supplied and stored timestamps to a common timezone before comparison, and test both explicit-offset and timezone-free forms.

[Replay timestamp handling](../backend/citypulse/api.py#L208)

## 7. An older response can overwrite a newly selected page

**Observed behavior.** The router passes the shared view element to each asynchronous page renderer. It checks whether the render is stale after the renderer returns, by which point the page may already have written its content to the shared element.

**Evidence and impact.** In a JavaScript check with simulated response delays, the Traffic response finished first and rendered under `/traffic`. The earlier Home response then finished and replaced it with Home content while the URL remained `/traffic`.

**Suggested fix.** Cancel or invalidate outstanding renders on navigation, and check that a response still belongs to the current render before changing the view.

[Router](../frontend/assets/js/app.js#L58) · [Home renderer](../frontend/assets/js/pages/home.js#L4) · [Traffic renderer](../frontend/assets/js/pages/traffic.js#L28)

## 8. Short-history forecast intervals use different features during validation and prediction

**Observed behavior.** Partial-history validation begins with features computed from the full dataset and masks selected columns. Custom forecasting computes the features directly from the supplied readings.

**Evidence and impact.** In a controlled feature comparison, the **two-reading** validation row retained a rolling mean built with three readings. The **twelve-reading** validation row retained a 24-hour rolling mean that included older readings. Both features differed from their values on the corresponding custom forecast rows. The reported short-history error and 90% interval offsets are therefore calibrated on inputs that differ from what the API serves for those history lengths.

**Suggested fix.** Recompute validation features from the same truncated histories accepted by custom forecasting, then regenerate the short-history MAE values and interval offsets.

[Partial-history validation](../backend/citypulse/train_traffic.py#L165) · [Forecast feature construction](../backend/citypulse/predict.py#L121) · [Rolling features](../backend/citypulse/traffic_features.py#L37)

## 9. Traffic checksum verification passes with no checksum manifest

**Observed behavior.** A missing checksum manifest is treated as an empty set of expected hashes. When a traffic file has no expected hash, the code reports its SHA-256 check as successful. The manifest under `data/raw/` is absent from Git because the data directory is ignored. The crash CSV separately has a pinned MD5 check.

**Evidence and impact.** A substitute traffic routes CSV in a temporary directory with no manifest returned `sha256_ok: true` and `ok: true`. On a clean checkout, the reported traffic file verification can therefore confirm file presence without confirming integrity against a known hash.

**Suggested fix.** Commit the expected checksum manifest in a tracked location, and treat a missing expected entry as unverified or failed.

[Checksum verification](../backend/citypulse/fetch_data.py#L40) · [Git ignore rules](../.gitignore#L4)

## Fix order

Address findings 1–3 first because they affect the accuracy claims and explanations shown to users. Findings 4–5 are the deployment priorities. Add regression checks for the timestamp cutoff, prediction-to-explanation consistency, and readiness states alongside the fixes.
