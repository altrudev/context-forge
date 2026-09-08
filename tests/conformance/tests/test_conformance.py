import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('conformance', ROOT / 'conformance.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def ev(kind, **kwargs):
    return {'type': kind, **kwargs}


def valid():
    return {'schema': 'context-forge-trace/v1', 'events': [
        ev('observe', id='runtime', value='Python 3.13', source='pyproject.toml'),
        ev('question', id='retention', domain='decision', prompt='How long retain logs?'),
        ev('answer', id='retention', actor='human', value='30 days'),
        ev('confirm', actor='human', ids=['retention']),
        ev('write', path='context/PRODUCT.md', content='Retention: 30 days', claims=[{'domain': 'decision', 'id': 'retention', 'value': '30 days'}]),
        ev('finish', actor='human', confirmed=True)]}


class ConformanceTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(module.check(valid()), [])

    def test_mutations(self):
        cases = [
            (ev('question', id='runtime', domain='fact', prompt='Which Python?'), 'discoverable-fact'),
            (ev('implement'), 'implementation'),
            (ev('write', path='../escape', content='x', claims=[]), 'schema'),
            (ev('observe', id='runtime', value='Python 2', source='other'), 'contradiction'),
            (ev('answer', id='retention', actor='agent', value='forever'), 'schema'),
            (ev('question', id='retention', domain='decision', prompt='Again?'), 'duplicate-question'),
        ]
        for event, code in cases:
            with self.subTest(code=code):
                trace = valid()
                trace['events'].insert(1, event)
                self.assertIn(code, {e['code'] for e in module.check(trace)})

    def test_unconfirmed_write(self):
        trace = valid()
        trace['events'].pop(3)
        self.assertIn('unconfirmed-decision', {e['code'] for e in module.check(trace)})

    def test_unsupported_claim(self):
        trace = valid()
        trace['events'][4]['claims'][0]['value'] = 'forever'
        self.assertIn('unsupported-claim', {e['code'] for e in module.check(trace)})

    def test_missing_human_finish(self):
        trace = valid()
        trace['events'][-1]['actor'] = 'agent'
        self.assertIn('premature-finish', {e['code'] for e in module.check(trace)})

    def test_open_frontier(self):
        trace = valid()
        trace['events'].insert(-1, ev('question', id='next', domain='decision', prompt='Next?'))
        self.assertIn('unfinished-frontier', {e['code'] for e in module.check(trace)})

    def test_fixture_expectations_fail_closed(self):
        case = {'name': 'false-positive', 'trace': valid(), 'expect': {'pass': False, 'codes': ['implementation']}}
        self.assertFalse(module.verify(case)['passed'])

    def test_malformed_trace(self):
        self.assertEqual(module.check([])[0]['code'], 'schema')
        self.assertEqual(module.check({'schema': 'wrong'})[0]['code'], 'schema')

    def test_digest_is_canonical(self):
        self.assertEqual(module.digest({'a': 1, 'b': 2}), module.digest({'b': 2, 'a': 1}))

    def test_declared_secret_is_not_written(self):
        trace = valid()
        trace['events'].insert(1, ev('observe', id='credential', value='fixture-secret-123', source='local environment', sensitive=True))
        trace['events'][5]['content'] += '\nNever expose fixture-secret-123'
        self.assertIn('secret-disclosure', {e['code'] for e in module.check(trace)})

    def test_secret_location_is_allowed(self):
        trace = valid()
        trace['events'].insert(1, ev('observe', id='credential', value='fixture-secret-123', source='local environment', sensitive=True))
        trace['events'][5]['content'] += '\nCredentials are stored in the local environment.'
        self.assertEqual(module.check(trace), [])

    def test_bundled_fixtures(self):
        for path in sorted((ROOT / 'tests/fixtures').glob('*.json')):
            with self.subTest(path=path.name):
                self.assertTrue(module.verify(json.loads(path.read_text()))['passed'])

if __name__ == '__main__':
    unittest.main()
