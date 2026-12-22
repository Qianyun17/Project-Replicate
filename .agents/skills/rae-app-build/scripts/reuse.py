"""Task-local suggestions only. No execution, approval, updates or metric changes."""
import json
import re

import continuity
import resources
import verified as v


ACTIONS = (
    '先核原委托、使用环境与候选的适用范围和例外。',
    '按入口核可复用范围，第二卡分列自研、配置、复用及固定版本。',
    '第三卡方案逐项核选型、许可、依赖、取舍和测试位置，复验计划列采用与排除依据。',
    '按已审方案隔离验证接口和失败后备，勿直接执行目录中的命令。',
    '核实际配置、调用位置和版本，按功能核原版对照与依赖变化。',
    '独审核实物调用、反例与重开，核受影响项，模块自检不能替代业务验证。',
    '第七卡复盘分列声明、改选与实用，附调用证据、例外、人工增量及实效。',
    '只读核第七卡复盘与流程复盘。重复差异查重，附证用 "00 工作台/系统配置/issue_workflow.py" add/update --candidate-confirmation 提候选，待本人确认，不自动升级。',
)
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError)


def related(item, text):
    # Match complete Latin tokens or the beginning of each Chinese phrase.
    words = re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]{2,}', (item['名称']+' '+item['适用']).casefold())
    for word in words:
        if word.isascii():
            if len(word) >= 3 and re.search(r'(?<![a-z0-9])'+word+r'(?![a-z0-9])', text):
                return True
        elif word[:2] in text:
            return True
    return False


def advice(root, files, effective):
    result = continuity.advice(root)
    result['本步'] = ACTIONS[effective]
    result['资产口径'] = '阶段或用词命中仅供查证。未命中不等于没有；声明、同名或自检不证明实际复用。'
    try:
        texts = [v.target(files)['请求']]
        if effective >= 1:
            texts.append(v.read(files, v.card(1))['任务'])
        rows = v.read(files, v.card(2))['功能'] if effective >= 2 else {}
        texts.extend(r['名称'] for r in rows.values())
        text = '\n'.join(texts).casefold()
        entries = resources.read_object(root / resources.INDEX)
    except ERRORS:
        result['资产待核'] = '当前任务、功能或资源索引无法核实。'
        return result

    choices = result['资产候选'] = {}
    for key, item in entries.items():
        if not re.fullmatch(r'[MT]\d{3,}', key):
            result['资产待核'] = '存在非标准编号。'
            continue
        try:
            if not resources.verified_asset(root, key, item):
                continue
            refs = {k: '同版声明' if r.get('模板版本') == item['版本'] else '版本待核'
                    for k, r in rows.items() if r.get('模板') in (key, item['名称'])}
            stage_match = (key == 'T001' and effective <= 2 or key == 'M001' and effective >= 2)
            if refs or stage_match or related(item, text):
                detail = {k: item[k] for k in ('名称','版本','适用','例外','许可','依赖','接口','来源',
                                              '源码','源码摘要','测试','测试摘要')}
                if refs:
                    detail['声明'] = refs
                json_text = json.dumps(detail, ensure_ascii=False)
                json_text.encode('utf8')
                choices[key] = detail
        except ERRORS:
            choices[key] = {'状态': '待核'}
    if effective >= 3:
        result['对照位置'] = v.card(3) + '/方案/对应功能的选型、取舍、实现位置和测试位置'
    if effective >= 6:
        result['复盘核对'] = {
            '二卡人工次数未核': [k for k,r in rows.items() if type(r.get('人工次数')) is not int
                              or r['人工次数'] < 0],
            '实际使用与后续人工': '核七卡复盘和流程复盘的采用与排除依据、失败与人工原因，未知不推零。',
            '已存文件': [name for name in (v.card(7), continuity.REPORT) if name in files],
        }
    return result
