import { startActivityTracking } from './activity-tracker.js';
startActivityTracking({
  context: () => window.fastlabAccount?.id ? { identity: window.fastlabAccount.id, module: 'workspace' } : null,
  report: delta => fetch('/api/telemetry/activity', {
    method: 'POST', credentials: 'same-origin', keepalive: true,
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': window.fastlabAccount?.csrf || '' },
    body: JSON.stringify({ metric_type: delta.metric_type, value: delta.value }),
  }),
});
