"""Validate a separate local web delivery. Never run untrusted PR code."""
import hashlib
import json
import re
from stage import STATE, STEPS, held, require
from project import unique

RECORD = '00 项目管理/本地网页验收.json'
REPORT = '05 测试与验收/本地验收.md'
CHECKS = ('检查启动', '检查网页', '检查续接')
LABEL = '本地网页版预览'
REQUIRED = {'README.md', 'requirements.txt', 'start.py', '启动网页版.command',
            '04 程序源码/server.py', '04 程序源码/index.html', '04 程序源码/app.js', REPORT}


def hashes(files):
    return {name: hashlib.sha256(body.encode()).hexdigest()
            for name, body in files.items() if name != RECORD}


def validate(project, before, after, paused):
    require(RECORD in before, '旧网页记录仅供已发布项目维护，新项目使用成品验收')
    prior = json.loads(before[RECORD], object_pairs_hook=unique)
    require(not paused and not held(before) and not held(after), '暂停中不能发布')
    require(RECORD in after and STATE not in after, '不能移除本地记录或混入正式阶段')
    for path, body in after.items():
        require(isinstance(body, str) and not any(part.startswith('.') and part != '.gitignore'
                or part in ('__pycache__', 'node_modules') for part in path.split('/'))
                and not path.startswith('00 项目管理/执行/') and not path.endswith(('.db','.sqlite','.pyc')),
                '本地分发包含工作文件或私有阶段材料')
    require(REQUIRED <= after.keys() and LABEL in after['README.md'], '缺网页入口、说明或发行标识')
    record = json.loads(after[RECORD], object_pairs_hook=unique)
    require(record['类型'] == LABEL and record['文件'] == hashes(after), '文件发生变化，须复验')
    report = after[REPORT]
    for step in STEPS:
        require(re.search(r'(?m)^## ' + step + r'\n[^#\n]{15,}', report), '缺少实核记录 '+step)
    require('原版未核' in report and '限制' in report, '请披露差异和未核范围')
    for check in CHECKS:
        path = '05 测试与验收/' + check
        require(path+'.py' in after and after.get(path+'.txt','').strip()
                and record['实测'][check] == {'退出码': 0, '输出': record['文件'][path+'.txt']},
                '缺少或失败的本地测试 '+check)
    rows = record['功能']
    require(isinstance(rows, dict) and prior['功能'].keys() <= rows.keys() and all(re.fullmatch('F[0-9]{3}', key) and value in
            ('程序对照','媒体回放','Chrome 专项') for key,value in rows.items()), '功能覆盖记录不完整')
    require(set(prior['草案']) <= set(record['草案']) and len(set(record['草案'])) == len(record['草案']) and all(re.fullmatch('R[0-9]{3}', k) for k in record['草案']),
            '草案须单列')
    require(all(k in after for k in before if k.startswith('04 程序源码/skills/') and k.endswith('/SKILL.md')),
            '写作技能不完整')
    return LABEL + ' · 原版逐项对照仅供参考，未授予原版一致性签收'
