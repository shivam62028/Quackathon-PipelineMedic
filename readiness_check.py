"""Read-only running-server checks. Never publishes a repair or consumes credits by default."""
import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler
from runtime_identity import build_id


def check_server(base, live=False, repo='shivam62028/Quackathon-PipelineMedic'):
    # The backend is local. Ignore corporate/system proxies for loopback requests.
    opener = build_opener(ProxyHandler({}))
    checks = []

    def request(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(base.rstrip('/') + path, data=data,
                      headers={'Content-Type': 'application/json'})
        with opener.open(req, timeout=180 if body else 30) as response:
            return json.load(response)

    def record(name, ok, detail):
        checks.append({'check': name, 'state': 'passed' if ok else 'blocked', 'detail': detail})

    try:
        status = request('/api/status')
        expected = build_id()
        record('Latest backend loaded', status.get('build_id') == expected,
               f"Expected {expected}; running {status.get('build_id', 'older server without build ID')}. "
               'Restart the backend after changes if these differ.')
        try:
            formats = request('/api/file-support')
            record('Multiple file formats', formats.get('version') == 1 and len(formats.get('demos', {})) >= 11,
                   f"{len(formats.get('demos', {}))} guided scenarios available.")
        except HTTPError as exc:
            record('Multiple file formats', False, f'HTTP {exc.code}; restart an older backend.')
        sandbox = request('/api/sandbox/status')
        record('Docker sandbox ready', bool(sandbox.get('ready')), sandbox.get('message', 'No runtime verdict.'))
        record('Live API key configured', bool(status.get('key_configured')),
               'Presence only; authentication and provider access require a live read check.')
        if live:
            report = request('/api/produck/preflight', {'repo': repo})
            failures = [f"{c['name']}: {c['detail']}" for c in report.get('checks', []) if not c['ok']]
            record('Live Produck read checks', bool(report.get('repair_ready')),
                   ' | '.join(failures) or report.get('note') or 'Read-only preflight; this does not prove repair publication or passing CI.')
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        record('Backend request', False, str(exc))
    return {'checks': checks, 'setup_ready': bool(checks) and all(c['state'] == 'passed' for c in checks),
            'separate_submission_checks': ['Real sandbox self-test and before/after repair comparison',
                                   'Latest-code repair PR and passing repair-commit CI',
                                   'Public repository updated and submission video recorded'],
            'note': 'This checks setup only. It never declares submission readiness or publishes changes.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Also use Produck credits for read-only preflight.')
    parser.add_argument('--repo', default='shivam62028/Quackathon-PipelineMedic')
    args = parser.parse_args()
    report = check_server('http://127.0.0.1:8067', args.live, args.repo)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['setup_ready'] else 1)
