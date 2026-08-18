# RCA — Observability and Performance Issues

## Summary

Three issues were identified and fixed:

1. Prometheus was configured to scrape the application on the wrong port.
2. HTTP request latency was incorrectly implemented as a Counter instead of a Histogram.
3. The `/slow` endpoint caused continuous memory growth under sustained load.

The issues were identified using Docker, Prometheus targets, Prometheus queries, and the provided sustained-load test.

## 1. Prometheus Metrics Collection Misconfiguration

### What was wrong

The Flask application was running on port `5000`, but Prometheus was configured to scrape:

```text
app:5001/metrics
```

Because the application was not listening on port `5001`, Prometheus could not collect the application metrics.

### How it was discovered

The Prometheus Targets page showed the application target as **DOWN** with a connection-refused error.

The application was confirmed to be listening on port `5000`.

The metrics endpoint was then tested directly:

```text
http://localhost:5000/metrics
```

It returned HTTP 200 OK and Prometheus-formatted metrics.

This confirmed that the application metrics endpoint was working and that the problem was the Prometheus scrape configuration.

### Fix

Changed the Prometheus target from:

```yaml
targets: ["app:5001"]
```

to:

```yaml
targets: ["app:5000"]
```

After restarting Docker Compose, the Prometheus target became UP.

## 2. Incorrect HTTP Latency Metric Type

### What was wrong

The application originally defined request latency using a Counter:

```python
REQUEST_LATENCY = Counter(
    "http_request_latency_seconds_total",
    "Total latency seconds",
    ["endpoint"]
)
```

A Counter is appropriate for monotonically increasing values such as request counts.

Latency is better represented using a Histogram because a Histogram allows the distribution of request durations to be measured and percentiles such as p95 and p99 to be calculated.

### How it was discovered

After fixing Prometheus scraping, the supplied load test was run for five minutes.

The application received approximately:

```text
/fast: 148 requests
/slow: 148 requests
```

The original latency metric showed approximately:

```text
/slow: 296.10 seconds
```

For 148 `/slow` requests:

```text
296.10 / 148 ≈ 2 seconds per request
```

This showed that the metric was accumulating request duration into a total rather than providing a latency distribution.

### Fix

The latency metric was changed from a Counter to a Histogram:

```python
REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds",
    "HTTP request latency in seconds",
    ["endpoint"]
)
```

Latency observations are now recorded using:

```python
REQUEST_LATENCY.labels(endpoint="/slow").observe(
    time.time() - start
)
```

instead of using `.inc()`.

### Verification

After the change, Prometheus exposed:

```text
http_request_latency_seconds_bucket
http_request_latency_seconds_count
http_request_latency_seconds_sum
```

A test `/slow` request produced approximately:

```text
count = 1
sum ≈ 2.0003 seconds
```

The request was also placed into the appropriate histogram bucket.

This confirmed that the latency metric was now a Histogram.

## 3. Memory Growth Under Sustained Load

### What was wrong

The `/slow` endpoint contained a module-level list:

```python
_leak = []
```

and on every request it executed:

```python
_leak.append("x" * 1024 * 1024)
```

This retained approximately 1 MB of data for every `/slow` request.

Because the list was never cleared, the retained memory continuously increased.

### How it was discovered

The supplied `load.sh` repeatedly called:

```text
/fast
/slow
```

for five minutes.

The following Prometheus metric was used:

```promql
process_resident_memory_bytes{job="app"}
```

### Before the fix

During the sustained load test, memory increased from approximately:

```text
34,369,536 bytes
```

to:

```text
189,296,640 bytes
```

During the same test, `/slow` received 148 requests.

The approximately 155 MB memory increase closely matched the approximately 1 MB allocation retained by each `/slow` request.

This demonstrated continuous memory growth under sustained load.

### Fix

The persistent memory allocation was removed:

```python
_leak = []
```

and:

```python
_leak.append("x" * 1024 * 1024)
```

were removed from the application.

The intentional two-second delay was retained:

```python
time.sleep(2)
```

because it is part of the `/slow` endpoint behavior and allows latency instrumentation to be tested.

### Verification after the fix

The same type of sustained workload was run again.

The application processed approximately:

```text
/fast: 147 requests
/slow: 148 requests
```

After the test, resident memory was approximately:

```text
34,275,328 bytes
```

Instead of increasing to approximately 189 MB, memory remained around the original baseline.

This confirmed that the unbounded memory growth had been removed.

## 4. Prometheus Alert

An alert was added to detect sustained application memory growth.

The alert is defined in `alerts.yml`:

```yaml
groups:
  - name: app-performance
    rules:
      - alert: AppMemoryIncreasing
        expr: deriv(process_resident_memory_bytes{job="app"}[10m]) > 1748
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Application memory is continuously increasing"
          description: "The application's resident memory has been increasing by more than 1 MiB per 10 minutes for at least 5 minutes."
```

The rule checks the trend of resident memory over a 10-minute window.

The `for: 5m` condition requires the memory-growth condition to remain true for five minutes before the alert fires.

### Alert configuration

Prometheus loads the rule using:

```yaml
rule_files:
  - /etc/prometheus/alerts.yml
```

The `alerts.yml` file is mounted into the Prometheus container through Docker Compose:

```yaml
- ./alerts.yml:/etc/prometheus/alerts.yml
```

### Verification

The Prometheus Rules page successfully loaded:

```text
AppMemoryIncreasing
```

and showed the rule in an OK/inactive state after the memory leak was fixed.

The alert condition was also checked directly using PromQL:

```promql
deriv(process_resident_memory_bytes{job="app"}[10m]) > 1048576
```

After the fix, this query returned no series, which is expected because the application was no longer showing the previous sustained memory growth.

## 5. Files Changed

The following files were changed:

- `app/app.py`
- `prometheus.yml`
- `docker-compose.yml`
- `alerts.yml`
- `RCA.md`

## 6. Final Outcome

The Prometheus scrape configuration was corrected and the application target is now healthy.

HTTP latency is now represented using a Histogram, allowing latency distribution and percentile analysis.

The sustained memory growth caused by the `/slow` endpoint was removed.

A Prometheus alert was added to detect future sustained memory growth.

The fixes were verified by running the application under sustained load and comparing Prometheus memory measurements before and after the changes.
