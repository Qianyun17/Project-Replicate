import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import test_verified
import dispatch
import rae


class JournalContext(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()
        self.binding = {'project': 'A'}
        with closing(dispatch.Journal(self.directory, self.binding, create=True)) as journal:
            self.head = rae.s.digest(journal.read())

    def test_read_after_create(self):
        original = dispatch.Journal(self.directory, self.binding, create=False)
        with original as journal:
            self.assertIs(journal, original)
            self.assertEqual(rae.s.digest(journal.read()), self.head)
        self.assertRaises(sqlite3.ProgrammingError, original.read)

    def test_exception_after_commit(self):
        failure = RuntimeError('after append')
        events = [{'id': 'first'}]
        with self.assertRaises(RuntimeError) as raised:
            with dispatch.Journal(self.directory, self.binding) as journal:
                journal.append(self.head, events)
                raise failure
        self.assertIs(raised.exception, failure)
        self.assertRaises(sqlite3.ProgrammingError, journal.read)
        with closing(dispatch.Journal(self.directory, self.binding)) as reopened:
            self.assertEqual(reopened.read(), events)

    def test_invalid_append_closes_without_writing(self):
        for binding, head in (({'project': 'B'}, self.head), (self.binding, '0' * 64)):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                with dispatch.Journal(self.directory, binding) as journal:
                    journal.append(head, [{'id': 'unexpected'}])
            self.assertRaises(sqlite3.ProgrammingError, journal.read)
        with dispatch.Journal(self.directory, self.binding) as reopened:
            self.assertEqual(reopened.read(), [])
