from flask import Flask
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
import time

app = Flask(__name__)

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["endpoint"]
)

REQUEST_LATENCY = Histogram(
    "http_request_latency_seconds",
    "HTTP request latency in seconds",
    ["endpoint"]
)

@app.route("/health")
def health():
    return "ok"

@app.route("/fast")
def fast():
    start = time.time()
    REQUEST_COUNT.labels(endpoint="/fast").inc()
    REQUEST_LATENCY.labels(endpoint="/fast").observe(time.time() - start)
    return "fast ok"

@app.route("/slow")
def slow():
    start = time.time()
    time.sleep(2)
    REQUEST_COUNT.labels(endpoint="/slow").inc()
    REQUEST_LATENCY.labels(endpoint="/slow").observe(time.time() - start)
    return "slow ok"

@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
