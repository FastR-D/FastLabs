import base64
import json
from urllib.parse import unquote_plus
from activity_telemetry import FastCASTelemetryReporter


def test_delivery_encodes_credentials_and_skips_unlinked_accounts(monkeypatch):
    monkeypatch.setenv('FASTLAB_WEB_FASTCAS_ISSUER', 'https://cas.test')
    monkeypatch.setenv('FASTLAB_WEB_FASTCAS_CLIENT_ID', 'labs+client')
    monkeypatch.setenv('FASTLAB_WEB_FASTCAS_CLIENT_SECRET', 'secret+%: space')
    monkeypatch.setattr('threading.Thread.start', lambda self: None)
    reporter = FastCASTelemetryReporter(subject_resolver=lambda user, issuer, client: 'central' if user == 'local' else None)
    received = []

    class Opener:
        def open(self, request, timeout):
            assert timeout == 4
            auth = base64.b64decode(request.get_header('Authorization').split()[1]).decode()
            assert tuple(unquote_plus(part) for part in auth.split(':', 1)) == ('labs+client', 'secret+%: space')
            received.extend(json.loads(request.data)['events'])
            return self
        def __enter__(self): return self
        def __exit__(self, *args): pass

    reporter._opener = Opener()
    reporter.emit('local', 'active_seconds', 7)
    reporter.emit('unlinked', 'active_seconds', 9)
    reporter.emit('local', 'active_seconds', 301)
    reporter._post(list(reporter._events))
    assert len(received) == 1
    assert received[0]['subject'] == 'central'
    assert received[0]['value'] == 7 and received[0]['unit'] == 'seconds'
    assert received[0]['idempotency_key'] and received[0]['occurred_at']
    reporter.close()
