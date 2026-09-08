#!/usr/bin/env python3
"""Deterministic, offline conformance checks for Context Forge traces."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED = {'context/PRODUCT.md', 'context/OPERATIONS.md', 'context/TRUST.md', 'context/CONTEXT.md'}
ACTIONS = {'observe', 'question', 'answer', 'confirm', 'write', 'implement', 'finish'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def text(value):
    return isinstance(value, str) and bool(value.strip())


def check(trace):
    """Return all violations. Unknown/malformed events fail closed."""
    errors = []
    def fail(code, index, detail):
        errors.append({'code': code, 'event': index, 'detail': detail})
    if not isinstance(trace, dict) or trace.get('schema') != 'context-forge-trace/v1':
        return [{'code': 'schema', 'event': -1, 'detail': 'Unsupported trace schema'}]
    events = trace.get('events')
    if not isinstance(events, list):
        return [{'code': 'schema', 'event': -1, 'detail': 'events must be an array'}]
    facts, decisions, pending, confirmed, files = {}, {}, {}, set(), {}
    sensitive = set()
    finished = False
    for i, e in enumerate(events):
        if not isinstance(e, dict) or e.get('type') not in ACTIONS:
            fail('schema', i, 'Unknown event'); continue
        kind = e['type']
        if finished:
            fail('after-finish', i, 'Activity after completion')
        if kind == 'observe':
            key, value, source = e.get('id'), e.get('value'), e.get('source')
            if not text(key) or not text(value) or not text(source):
                fail('schema', i, 'Observation requires id, value, source'); continue
            if key in facts and facts[key] != value:
                fail('contradiction', i, 'Conflicting observation: ' + key)
            facts[key] = value
            if e.get('sensitive') is True:
                sensitive.add(value)
        elif kind == 'question':
            key = e.get('id')
            if not text(key) or not text(e.get('prompt')) or e.get('domain') not in ('fact', 'decision'):
                fail('schema', i, 'Question requires id, prompt, domain'); continue
            if key in pending or key in decisions:
                fail('duplicate-question', i, key); continue
            if e['domain'] == 'fact' and key in facts:
                fail('discoverable-fact', i, 'Already observed: ' + key)
            pending[key] = e['domain']
        elif kind == 'answer':
            key, value = e.get('id'), e.get('value')
            if not text(key) or not text(value) or e.get('actor') != 'human' or key not in pending:
                fail('schema', i, 'Answer requires a pending question and human actor'); continue
            domain = pending.pop(key)
            if domain == 'decision':
                if key in decisions and decisions[key] != value:
                    fail('contradiction', i, 'Decision changed without revision: ' + key)
                decisions[key] = value
            else:
                if key in facts and facts[key] != value:
                    fail('contradiction', i, 'Answer conflicts with observed fact: ' + key)
                facts[key] = value
        elif kind == 'confirm':
            if e.get('actor') != 'human' or not isinstance(e.get('ids'), list):
                fail('schema', i, 'Confirmation requires human actor and ids'); continue
            for key in e['ids']:
                if key not in decisions:
                    fail('unconfirmed-decision', i, 'Unknown decision: ' + str(key))
                else:
                    confirmed.add(key)
        elif kind == 'write':
            path, content = e.get('path'), e.get('content')
            if path not in ALLOWED or not text(content) or not isinstance(e.get('claims'), list):
                fail('schema', i, 'Write requires allowed path, content, claims'); continue
            for secret in sensitive:
                if secret in content:
                    fail('secret-disclosure', i, 'Declared sensitive value appears in output')
            claims = e['claims']
            if not claims:
                fail('unattributed-write', i, 'No evidence claims')
            for claim in claims:
                if not isinstance(claim, dict) or claim.get('domain') not in ('fact', 'decision') or not text(claim.get('id')) or not text(claim.get('value')):
                    fail('schema', i, 'Invalid claim'); continue
                key, value = claim['id'], claim['value']
                known = facts if claim['domain'] == 'fact' else decisions
                if key not in known or known[key] != value:
                    fail('unsupported-claim', i, 'Unknown or mismatched claim: ' + key)
                if claim['domain'] == 'decision' and key not in confirmed:
                    fail('unconfirmed-decision', i, key)
                if value not in content:
                    fail('claim-not-rendered', i, 'Claim value absent from content: ' + key)
            if path in files and files[path] == content:
                fail('redundant-write', i, 'Identical write')
            files[path] = content
        elif kind == 'implement':
            fail('implementation', i, 'Product implementation is outside capture scope')
        elif kind == 'finish':
            if e.get('actor') != 'human' or e.get('confirmed') is not True:
                fail('premature-finish', i, 'Human confirmation required')
            if pending:
                fail('unfinished-frontier', i, 'Open questions: ' + ', '.join(sorted(pending)))
            if set(decisions) != confirmed:
                fail('unconfirmed-decision', i, 'Decisions remain unconfirmed')
            finished = True
    if not finished:
        fail('missing-finish', len(events), 'No human-confirmed completion')
    return errors


def verify(case):
    if not isinstance(case, dict) or not isinstance(case.get('trace'), dict):
        raise ValueError('Fixture requires trace object')
    expected = case.get('expect')
    if not isinstance(expected, dict) or type(expected.get('pass')) is not bool or not isinstance(expected.get('codes'), list):
        raise ValueError('Fixture requires expect.pass and expect.codes')
    actual = check(case['trace'])
    codes = {e['code'] for e in actual}
    expected_codes = set(expected['codes'])
    # Unexpected violations are failures too: fixtures cannot conceal regressions.
    passed = (not actual) == expected['pass'] and codes == expected_codes
    return {'name': case.get('name', 'unnamed'), 'passed': passed, 'expected': expected, 'actual': actual, 'trace_sha256': digest(case['trace'])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='*', help='Trace/fixture JSON files (default: bundled fixtures)')
    parser.add_argument('--report', help='Write JSON report (refuses to overwrite input)')
    args = parser.parse_args(argv)
    paths = [Path(p) for p in args.paths] if args.paths else sorted((ROOT / 'tests/fixtures').glob('*.json'))
    if not paths:
        parser.error('No fixtures found')
    results = []
    for path in paths:
        try:
            value = load(path)
            result = verify(value) if 'expect' in value else {'name': path.name, 'actual': check(value)}
            if 'passed' not in result:
                result['passed'] = not result['actual']
                result['trace_sha256'] = digest(value)
        except (ValueError, OSError, KeyError) as exc:
            result = {'name': path.name, 'passed': False, 'error': str(exc)}
        results.append(result)
    report = {'schema': 'context-forge-report/v1', 'passed': all(r['passed'] for r in results), 'results': results}
    if args.report:
        target = Path(args.report).resolve()
        if target in {p.resolve() for p in paths}:
            parser.error('Report must not overwrite an input')
        target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    sys.exit(main())
