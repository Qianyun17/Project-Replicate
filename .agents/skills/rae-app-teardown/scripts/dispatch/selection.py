"""Use bounded manifest descriptions and the operator's output goal, not repository identity."""
import json,re
from pathlib import Path
import fnmatch
# Filename hints alone miss software that generates an artifact without bundling an example.
RULES=[
 (r'\b(?:xlsx|workbooks?|spreadsheets?|excel)\b|工作簿|电子表格|表格公式|费用清单',(66,), '工作表、公式和缓存'),
 (r'\b(?:pptx|powerpoint|presentations?|slideshows?)\b|演示文稿|幻灯片',(67,), '页、形状和图表系列'),
 (r'\bpdf\b|可移植文档',(64,65),'页数、文字与渲染'),
 (r'\b(?:video|videos|mp4|webm|movies?)\b|视频|短片|逐帧',(58,59,61),'时长、边界和帧序列'),
 (r'\b(?:png|jpeg|webp|image processing)\b|像素|图像缩放',(62,61),'尺寸与像素'),
 (r'\b(?:sqlite3?|embedded database)\b|嵌入式数据库',(50,),'表结构与重开'),
 (r'\bpostgres(?:ql)?\b',(51,),'隔离库数据恢复'),
 (r'\bpocketbase\b',(52,),'集合与分页'),
 (r'\b(?:flutter|dart)\b',(41,42),'移动控件及逻辑'),
 (r'\b(?:android|apk)\b|安卓应用',(48,13),'应用资源与构建'),
 (r'\b(?:typescript|tsx)\b',(35,),'类型约束'),
 (r'\b(?:archive|zip|7z)\b|压缩包',(70,),'归档完整性'),
 (r'\b(?:react|jsx)\b',(37,),'组件渲染'),
 (r'\bvue\b',(38,),'组件绑定'),
 (r'\b(?:electron|tauri)\b',(39,40),'桌面应用持久化'),
 (r'状态机|状态转移|多步交互|finite state',(21,22),'动作与状态轨迹'),
 (r'回归|输出对照|边界测试',(56,57),'独立预期与实际输出'),
]
def hints(text):
    return {i:reason for pattern,ids,reason in RULES if re.search(pattern,text[:4000],re.I) for i in ids}


def detect(manifests):
    tags={}
    for name,b in manifests.items():
        if name not in ('pyproject.toml','Cargo.toml','package.json','pubspec.yaml','setup.cfg'):continue
        if not isinstance(b,bytes) or len(b)>256000:continue
        try:
            if name.endswith('.toml'):
                try:
                    import tomllib
                except ImportError:
                    try:
                        import tomli as tomllib
                    except ImportError:
                        # Only recover simple quoted descriptions, without evaluating TOML.
                        desc=re.search(r"""(?m)^[ \t]*description[ \t]*=[ \t]*(["'])([^"'\r\n]+)\1[ \t]*(?:#.*)?$""",b.decode())
                        if desc:
                            tags.update({i:name+' · 简化读取 · '+why for i,why in hints(desc[2]).items()})
                        continue
                obj=tomllib.loads(b.decode())
                obj=obj.get('project',obj.get('package',{}))
            elif name=='package.json':obj=json.loads(b)
            else:obj={'description':' '.join(re.findall(r'(?im)^description\s*[:=]\s*([^\n]+)',b.decode()))}
            if not isinstance(obj,dict):continue
            text=obj.get('description','')
            words=obj.get('keywords',[])
            if not isinstance(text,str):continue
            if isinstance(words,list):text+=' '+' '.join(t for t in words if isinstance(t,str))
            tags.update({i: name+' · '+reason for i,reason in hints(text).items()})
        except (UnicodeError,ValueError,RecursionError,AttributeError):continue
    return tags

def select(question='', manifests=None, names=()):
    """Only accept caller-verified material. Output is advice, never execution permission."""
    cards=json.loads(Path(__file__).with_name('contracts.json').read_text(encoding='utf-8'))
    reasons=detect(manifests or {})
    reasons.update(hints(question))
    for key,card in cards.items():
        i=int(key)
        if any(q.casefold() in question.casefold() for q in card['questions'] if q):
            reasons.setdefault(i, '问题描述')
        if any(fnmatch.fnmatchcase(n.rsplit('/',1)[-1],pattern) for n in names for pattern in card['patterns']):
            reasons.setdefault(i, '文件类型')
    return [dict(id=i,reason=why,**cards[str(i)]) for i,why in reasons.items() if i not in (18,26)]
