"""Bounded line diff retaining line endings and selected invisible characters."""
import difflib


def fidelity(original, candidate):
    if candidate is None:
        return "缺少候选稿，不能判断保真。请把待比对的 TXT 作为临时附件加入。"
    if original == candidate:
        return f"逐字相同 · 共 {len(original.encode())} 字节，换行符与空白一致。"
    import re

    def split(text):
        chunks = re.split(r'(\r\n|\r|\n)', text)
        return [chunks[i] + chunks[i + 1] for i in range(0, len(chunks) - 1, 2)] + (
            [chunks[-1]] if chunks[-1] else []
        )

    diff = difflib.unified_diff(split(original), split(candidate), fromfile='原稿', tofile='候选稿', n=1)
    labels = {'\ufeff': 'BOM', '\t': 'Tab', '\u200b': '零宽空格', '\u00a0': '不换行空格'}
    hidden = re.compile(r'[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x85\xa0\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]')

    def display(m):
        ch = m[0]
        return '〔' + labels.get(ch, f'U+{ord(ch):04X}') + '〕'

    parts = []
    size = 0
    for i, row in enumerate(diff):
        if i < 2 or row.startswith('@@ '):
            line = row
        else:
            if row.endswith('\r\n'):
                row, marker = row[:-2], '␍␊'
            elif row.endswith('\n'):
                row, marker = row[:-1], '␊'
            elif row.endswith('\r'):
                row, marker = row[:-1], '␍'
            else:
                marker = '〔行末无换行〕'
            line = hidden.sub(display, row) + marker + '\n'
        if size + len(line) > 3600:
            parts.append('…差异节选，后续内容未显示。请分段比对。')
            break
        parts.append(line)
        size += len(line)
    return "存在差异，原稿未改。请核对授权范围。\n" + ''.join(parts)
