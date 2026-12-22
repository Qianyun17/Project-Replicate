import copy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_packaged_entry as base
import guide_examples as g

v, s = base.v, base.s
ROOT = '07 成品与交付/Units'
INPUT = ROOT + '/data.bin'
DOC = 'README.md'
REF = b'See example A in README.\n'
A = sys.executable.encode() + b' start.py A data.bin'
B = sys.executable.encode() + b' start.py B data.bin'
OUT = b'\n90\n'
LAYOUT = [b'A\n', 'command', b'\n', 'stdout', b'rc=', 'code', b'\n']
SECOND = [b'B\n', 'stdout', b'run ', 'command', b'\n']


class Examples(unittest.TestCase):
    def prepare(self, a=A, output=OUT, code=b'0', b=B, second=OUT, distinct=False):
        fixture = base.PackagedEntry()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        program = b'import sys\nsys.stdout.reconfigure(newline=chr(10))\nif len(sys.argv)>1: assert open(sys.argv[2],"rb").read()==bytes([255])\nprint("\\n90")'
        if distinct:
            program = program.replace(b'print(', b'print("45" if sys.argv[1:2]==["B"] else ')
        fixture.entry.write_bytes(program)
        blocks = []
        for name, data in [(DOC,b'A\n'+a+b'\n'+output+b'rc='+code+b'\n'),
                           (v.MANUAL,REF), (v.MANUAL,b'B\n'+second+b'run '+b+b'\n')]:
            path = fixture.p/name
            with path.open('ab') as f:
                start = f.tell()
                f.write(data)
                blocks.append((name,start,f.tell()))
        self.assertIn('guide_examples.compare', fixture.t.act('status')[0]['交付检查'])
        self.assertTrue(fixture.t.act('run')[1])
        self.files = s.snapshot(fixture.p)
        self.bundle = {k:s.raw(self.files[k]) for k in (base.ENTRY, INPUT, DOC, v.MANUAL)}
        self.pin = g.pin(self.files,self.bundle)
        self.examples, self.runs = [], []
        with tempfile.TemporaryDirectory() as tmp:
            for name,data in self.bundle.items():
                path = Path(tmp)/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(data)
            for key in ('A','B'):
                placement = [(*blocks[0],LAYOUT), (*blocks[1],REF)] if key=='A' else [(*blocks[2],SECOND)]
                self.examples.append(dict(id=key,command=A if key=='A' else B,blocks=placement,
                    cwd=ROOT,argv=[sys.executable,'start.py',key,'data.bin'],stdin=b'',inputs={INPUT:v.sha(b'\xff')},
                    stdout=b'45\n' if distinct and key=='B' else OUT,stderr=b'',code=0))
                cwd = Path(tmp)/ROOT
                # Fixed synthetic invocations, never sourced from Markdown.
                call = subprocess.run([sys.executable,'start.py',key,'data.bin'],cwd=cwd,
                                      input=b'',capture_output=True,timeout=10)
                self.runs.append(dict(id=key,run='fixture-'+key,pin=self.pin,cwd=cwd.relative_to(tmp).as_posix(),
                    argv=call.args,stdin=b'',inputs={INPUT:v.sha((cwd/'data.bin').read_bytes())},
                    stdout=call.stdout,stderr=call.stderr,code=call.returncode))

    def check(self, **changes):
        options = dict(frozen=self.pin,examples=self.examples,runs=self.runs,covered=True)
        return g.compare(self.files,self.bundle,**{**options,**changes})

    def test_real_and_wrong_receipts(self):
        self.prepare()
        self.assertTrue(self.check()['仅列明范围相符'])
        for field, value in [('cwd','.'),('stdin',b' '),('argv',['python','start.py']),
                             ('stdout',b'90\n'),('stdout',b'\n90'),('code',False),('code',1),
                             ('inputs',{}),('pin','old'),('run','fixture-B')]:
            bad = [dict(self.runs[0], **{field:value}), self.runs[1]]
            self.assertFalse(self.check(runs=bad)['仅列明范围相符'],field)
        for bad in [self.runs[:1],self.runs*2,[dict(self.runs[1],id='A'),dict(self.runs[0],id='B')]]:
            self.assertFalse(self.check(runs=bad)['仅列明范围相符'])
        del self.runs[0]['stderr']
        self.assertIn('stderr',self.check()['逐例']['A'])

    def test_manifest_and_input(self):
        self.prepare()
        self.assertFalse(self.check(covered=False)['仅列明范围相符'])
        self.assertFalse(self.check(frozen='old')['仅列明范围相符'])
        duplicate = copy.deepcopy(self.examples)
        duplicate[1]['blocks'].append(duplicate[0]['blocks'][1])
        self.assertTrue(all('区间重叠' in v for v in self.check(examples=duplicate)['逐例'].values()))
        self.bundle[INPUT] = b'other'
        with self.assertRaises(ValueError):
            self.check()

    def test_driver_success_and_first_blank_missing(self):
        self.prepare(output=b'90\n')
        self.assertIn(OUT,self.bundle[DOC])
        self.assertEqual(self.check()['逐例'],{'A':[DOC],'B':[]})

    def test_swapped_commands_and_changed_exit(self):
        self.prepare(a=B,b=A,code=b'1')
        self.assertEqual(self.check()['逐例'],{'A':[DOC],'B':[v.MANUAL]})

    def test_plain_hex_and_unpaired(self):
        label = '标准输出十六进制为 '.encode()
        self.prepare(output=label+b'0a39300a')
        a = self.examples[0]
        doc, start, end, _ = a['blocks'][0]
        layout = [b'A\n','command',b'\n'+label,'stdout.digits',b'rc=','code',b'\n']
        a['blocks'][0] = doc,start,end,layout
        self.assertTrue(self.check()['仅列明范围相符'])
        self.assertIsNone(g._block(['stderr.digits'],a)[0])
        self.assertEqual(g._block(['stderr.hex'],a)[0], b'hex:')
        a['stderr'] = self.runs[0]['stderr'] = OUT
        layout[3] = 'stderr.digits'
        self.assertFalse(self.check()['仅列明范围相符'])
        a['stderr'] = self.runs[0]['stderr'] = b''
        layout[3] = 'stdout.digits'
        cut = start + 2 + len(A)
        a['blocks'] = [(doc,start,cut,layout[:2]), (doc,cut,end,layout[2:])]
        self.assertFalse(self.check()['仅列明范围相符'])

    def test_wrong_output_positions(self):
        self.prepare(output=b'45\n',second=OUT,distinct=True)
        self.assertEqual([r['stdout'] for r in self.runs],[OUT,b'45\n'])
        self.assertIn(OUT, self.bundle[v.MANUAL])
        self.assertIn(b'45\n', self.bundle[DOC])
        self.assertEqual(self.check()['逐例'], {'A':[DOC],'B':[v.MANUAL]})
