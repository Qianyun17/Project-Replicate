import json
import unittest
import test_independent14 as baseline
import receipt
import stage


class Receipt(unittest.TestCase):
    def setUp(self):
        fixture = baseline.Gate()
        fixture.setUp()
        fixture.add_case('正常')
        self.files = fixture.f
        prior, event = fixture.events
        self.auth = dict(installation='install1', method='build1', dispatch='turn1',
                         reviewer='reviewer', operator='operator')
        prior['authority'] = self.auth
        self.events = [prior]
        obs = {}
        for role in ('original','execution','review'):
            data = json.loads(self.files[event[role]])
            data['binding'] = stage.digest(prior)
            if role == 'review':
                data['observations'] = obs
            name = '00 项目管理/本机独验/' + role + '/10.json'
            self.files[name] = json.dumps(data)
            obs[role] = receipt.review.sha(self.files[name])

    def receive(self, events, **updates):
        return receipt.receive(self.files, events, '10', authority={**self.auth, **updates},
                               received_at=100, decision='实测')

    def test_receive(self):
        result = self.receive(self.events)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(len(result), 2)
        for events in (result, self.events+[dict(kind='withdraw',time=90,id='w',lock_id='10')],
                       self.events+[{**self.events[0], 'id':'20', 'time':90}]):
            with self.assertRaises(ValueError):
                self.receive(events)
        for field in self.auth:
            with self.assertRaises(ValueError):
                self.receive(self.events, **{field:'wrong'})
        path = result[-1]['review']
        self.files[path] = '{}'
        with self.assertRaises((KeyError,ValueError)):
            self.receive(self.events)
        del self.files[path]
        with self.assertRaises(ValueError):
            self.receive(self.events)

    def test_query(self):
        events = self.receive(self.events)
        head = stage.digest(events)
        read = receipt.reader_for({'method':'one'}, events, authorized_head=lambda:head)
        self.assertEqual(len(read({'method':'one'})['events']),2)
        with self.assertRaises(ValueError):
            read({'method':'other'})
        head = None
        with self.assertRaises(ValueError):
            read({'method':'one'})

    def test_scoped_reader(self):
        from unittest.mock import patch
        events = self.receive(self.events)
        ctx = {'method':'build1','project':'A'}
        binding = dict(context=ctx, installation='install1',
                       raw_target=events[0]['lock']['project'])
        granted = stage.digest([binding, stage.digest(events)])
        read = receipt.status_reader(binding, events, current_grant=lambda:granted)
        with patch.object(receipt, 'installation_id', return_value='install1'):
            self.assertEqual(read(ctx)['events'], events)
            with self.assertRaises(ValueError):
                read({**ctx,'project':'B'})
            with self.assertRaises(ValueError):
                read({**ctx,'method':'build2'})
            with patch.object(receipt, 'installation_id', return_value='install2'):
                with self.assertRaises(ValueError):
                    read(ctx)
            granted = None
            with self.assertRaises(ValueError):
                read(ctx)
