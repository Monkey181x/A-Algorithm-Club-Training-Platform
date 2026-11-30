from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from .models import Team, TeamMembership, TrackerCatalog
from .tasks import refresh_tracker_catalog
from .tracker_sources import contest, problem


class AtCoderTrackerTests(TestCase):
    def test_refresh_uses_each_contests_index_for_reused_problems(self):
        user = User.objects.create_user('atcoder-reader')
        team = Team.objects.create(name='Tracker', code='TRACKER', created_by=user)
        TeamMembership.objects.create(user=user, team=team, display_name='Reader')
        self.client.force_login(user)

        abc, adt = 'abc473', 'adt_easy_20261127_2'
        base = f'https://atcoder.jp/contests/{abc}'
        previous = contest(abc, 'ABC473', base)
        previous['problems'] = [problem('abc473_b', 'C', 'C. Old Maid', base + '/tasks/abc473_b')]
        catalog = TrackerCatalog.objects.create(kind='atcoder', contests=[previous])

        names = ['Second Half Sum', 'Old Maid', 'Change Schools', 'Coefficient Stair',
                 'K-Divisible Subarrays', 'A/AB Insertion', 'Wipeout']
        problems, pairs = [], []
        for index, global_index, name in zip('ABCDEFG', 'ACEGHIG', names):
            pid = f'abc473_{index.lower()}'
            problems.append({'id': pid, 'problem_index': global_index, 'name': name,
                             'title': f'{global_index}. {name}'})
            pairs.append({'contest_id': abc, 'problem_id': pid, 'problem_index': index})
        # Older association records can omit the index or supply an empty value.
        del pairs[0]['problem_index']
        pairs[-1]['problem_index'] = ''
        pairs.append({'contest_id': adt, 'problem_id': 'abc473_b', 'problem_index': 'C'})
        resources = {
            'contests.json': [{'id': abc, 'title': 'ABC473'}, {'id': adt, 'title': 'ADT'}],
            'problems.json': problems,
            'contest-problem.json': pairs,
            'problem-models.json': {'abc473_b': {'difficulty': 800}},
        }
        response = self.client.post('/api/trackers/atcoder/refresh')
        self.assertEqual(response.status_code, 202)
        catalog.refresh_from_db()
        with patch('club.tracker_sources.PublicRemote') as remote:
            remote.return_value.json.side_effect = lambda url, **kw: resources[url.rsplit('/', 1)[1]]
            refresh_tracker_catalog('atcoder', str(catalog.token))

        result = self.client.get('/api/trackers/atcoder').json()
        self.assertEqual(result['status'], 'ready')
        contests = {c['id']: c['problems'] for c in result['contests']}
        self.assertEqual([p['label'] for p in contests[abc]], list('ABCDEFG'))
        for cid, row, label in [(abc, contests[abc][1], 'B'), (adt, contests[adt][0], 'C')]:
            self.assertEqual((row['key'], row['label'], row['title'], row['difficulty']),
                             ('abc473_b', label, 'Old Maid', 800))
            self.assertEqual(row['url'], f'https://atcoder.jp/contests/{cid}/tasks/abc473_b')
