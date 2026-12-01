"""Best-effort FastCAS activity delivery; request paths only enqueue in memory.

The bounded buffer drops new events when full or contended. Failed batches are
discarded without retries, logging credentials, or affecting user operations.
"""
from __future__ import annotations

import base64
from collections import deque
from datetime import datetime, timezone
import json
import os
import threading
import time
from urllib.parse import quote, urlsplit
import urllib.request
import uuid


METRICS = {
    "active_seconds": ("workspace", "seconds", 300),
    "tasks_created": ("tasks", "count", 1),
    "ai_runs": ("agent", "count", 1),
}


def normalize_event(subject, metric_type, value=1, *, resource_id="", idempotency_key=None):
    """Return an allowlisted wire event, or None for malformed input."""
    try:
        module, unit, maximum = METRICS[metric_type]
        if type(value) is not int or not 1 <= value <= maximum:
            return None
        key = idempotency_key if idempotency_key is not None else "fastlabs:" + uuid.uuid4().hex
        fields = ((subject, 1), (key, 1), (resource_id, 0))
        if any(not isinstance(text, str) or not minimum <= len(text) <= 128
               or "\0" in text for text, minimum in fields):
            return None
        for text, _ in fields:
            text.encode("utf-8")
        if not subject.strip() or not key.strip():
            return None
        return {
            "subject": subject, "metric_type": metric_type, "value": value,
            "module": module, "unit": unit, "resource_id": resource_id,
            "idempotency_key": key,
            "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
    except Exception:
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward the client secret to a redirect target.
        return None


class FastCASTelemetryReporter:
    MAX_EVENTS = 500
    BATCH_SIZE = 200
    FLUSH_THRESHOLD = 20
    FLUSH_INTERVAL = 10.0
    TIMEOUT = 4.0

    def __init__(self, subject_resolver=None):
        self.enabled = False
        self._events = deque(maxlen=self.MAX_EVENTS)
        self._condition = threading.Condition()
        self._stopped = False
        self._thread = None
        self._subject_resolver = subject_resolver
        try:
            def setting(name):
                return (os.getenv("FASTLAB_WEB_FASTCAS_" + name, "").strip())

            self.issuer = setting("ISSUER").rstrip("/")
            self.client_id = setting("CLIENT_ID")
            secret = setting("CLIENT_SECRET")
            if not all((self.issuer, self.client_id, secret)):
                return
            parsed = urlsplit(self.issuer)
            if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query or parsed.fragment):
                return
            self._url = self.issuer + "/api/v1/telemetry/events"
            # FastCAS decodes OAuth Basic credentials before verifying them.
            credentials = f"{quote(self.client_id, safe='')}:{quote(secret, safe='')}"
            self._authorization = "Basic " + base64.b64encode(credentials.encode()).decode("ascii")
            self._opener = urllib.request.build_opener(_NoRedirect())
            self._thread = threading.Thread(target=self._run, name="fastcas-telemetry", daemon=True)
            self.enabled = True
            self._thread.start()
        except Exception:
            self.enabled = False

    def emit(self, subject, metric_type, value=1, **kwargs):
        """Never wait for a lock, perform I/O, or raise into an API handler."""
        try:
            if not self.enabled:
                return
            event = normalize_event(subject, metric_type, value, **kwargs)
            if event is None or not self._condition.acquire(blocking=False):
                return
            try:
                if self._stopped or len(self._events) >= self.MAX_EVENTS:
                    return
                self._events.append(event)
                if len(self._events) >= self.FLUSH_THRESHOLD:
                    self._condition.notify()
            finally:
                self._condition.release()
        except Exception:
            pass

    def close(self):
        """Request a final background flush without waiting on network I/O."""
        with self._condition:
            self._stopped = True
            self._condition.notify()

    def _run(self):
        deadline = time.monotonic() + self.FLUSH_INTERVAL
        while True:
            with self._condition:
                while (not self._stopped and len(self._events) < self.FLUSH_THRESHOLD
                       and time.monotonic() < deadline):
                    self._condition.wait(timeout=max(0, deadline - time.monotonic()))
                batch = [self._events.popleft() for _ in range(min(len(self._events), self.BATCH_SIZE))]
                stopped = self._stopped and not self._events
            if batch:
                self._post(batch)
            if stopped:
                return
            deadline = time.monotonic() + self.FLUSH_INTERVAL

    def _post(self, events):
        try:
            if self._subject_resolver:
                # Resolve each account once per batch, entirely off the request path.
                subjects = {event["subject"] for event in events}
                resolved = {subject: self._subject_resolver(subject, self.issuer, self.client_id)
                            for subject in subjects}
                events = [dict(event, subject=resolved[event["subject"]])
                          for event in events if resolved[event["subject"]]]
            if not events:
                return
            request = urllib.request.Request(
                self._url, data=json.dumps({"events": events}).encode("utf-8"), method="POST",
                headers={"Content-Type": "application/json", "Authorization": self._authorization,
                         "X-FastCAS-Activity-Aggregation": "daily"},
            )
            with self._opener.open(request, timeout=self.TIMEOUT):
                pass
        except Exception:
            pass
