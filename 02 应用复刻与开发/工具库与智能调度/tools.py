"""Read and verify explicitly selected local tool entries. Never runs target projects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
TOOLS = json.loads((ROOT / 'tools.json').read_text(encoding='utf-8'))
DEFAULT = Path.home() / '.project-replicate' / 'tool-paths.json'


def fingerprint(path):
    if not path.is_file():
        raise ValueError('入口必须是普通文件')
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def bind(path, tool):
    if not path.is_absolute():
        raise ValueError('请使用绝对路径')
    if tool['kind'] == '命令' and not os.access(path, os.X_OK):
        raise ValueError('没有执行权限')
    if path.name not in tool['files']:
        raise ValueError('入口名应为 ' + ', '.join(tool['files']))
    return dict(path=str(path), sha256=fingerprint(path))


def register(config, entries):
    # New files only. Never overwrite another installation or update pins silently.
    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(config, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        json.dump(entries, out, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description='查询工具、登记本机入口、检查变化。只接受明确指定的编号。')
    parser.add_argument('--config', type=Path, default=DEFAULT)
    parser.add_argument('action', choices=['list', 'show', 'find', 'init', 'check', 'path', 'probe'])
    parser.add_argument('id', nargs='?', type=int)
    parser.add_argument('--paths', type=Path, help='本机 JSON，编号映射到已审核绝对路径')
    parser.add_argument('--java', type=Path, help='登记已核实的 JDK bin/java')
    args = parser.parse_args()
    if args.java and args.action != 'init':
        parser.error('--java 仅用于 init')
    key = str(args.id)
    if args.id is not None and key not in TOOLS:
        parser.error('无此编号，使用 list 查看')
    if args.action in ('show','path','probe') and args.id is None:
        parser.error('需要指定一个编号')
    selected = {key: TOOLS[key]} if args.id is not None else TOOLS
    if args.action == 'show':
        print((ROOT / TOOLS[key]['doc']).read_text(encoding='utf-8'))
        return 0
    if args.action == 'init':
        if not args.paths or args.id is not None:
            parser.error('init 需要 --paths 指定本机路径表，不接受编号')
        paths = json.loads(args.paths.read_text(encoding='utf-8'))
        if not isinstance(paths, dict) or not paths or not set(paths).issubset(TOOLS):
            parser.error('路径表为空或包含未知编号')
        mapping = {i: bind(Path(p), TOOLS[i]) for i, p in paths.items()}
        if args.java:
            mapping['java'] = bind(args.java, {'kind':'命令', 'files':['java','java.exe']})
        register(args.config, mapping)
        print(f'登记 {len(paths)} 项，尚未运行工具')
        return 0
    entries = {}
    if args.action in ('check','path','probe'):
        entries = json.loads(args.config.read_text(encoding='utf-8'))
    ok = True
    for i, tool in selected.items():
        title = f"{i} {tool['name']}"
        if args.action == 'list':
            print(title, tool['kind'], tool['doc'])
            continue
        if args.action == 'find':
            found = [shutil.which(n) for n in tool['files']] if tool['kind']=='命令' else []
            print(title, next(filter(None,found), '按说明指定 ' + tool['files'][0]))
            continue
        try:
            if i not in entries:
                raise ValueError('尚未登记')
            entry = entries[i]
            path = Path(entry['path'])
            if bind(path, tool) != entry:
                raise ValueError('文件已改变，请重新核实来源和版本')
            if args.action == 'path':
                print(path)
            elif args.action == 'probe':
                # Only fixed, non-business probes. No shell or commands from configuration.
                options = PROBES.get(int(i))
                if options is None:
                    raise ValueError('不支持通用探测，请用 show 查专用步骤')
                env = os.environ.copy()
                if i == '6' and '46' in entries:
                    runtime = Path(entries['46']['path'])
                    if bind(runtime, TOOLS['46']) != entries['46']:
                        raise ValueError('.NET 入口变化')
                    env['DOTNET_ROOT'] = str(runtime.resolve().parent)
                if i in ('10','13','45') and 'java' in entries:
                    java = Path(entries['java']['path'])
                    if bind(java, {'kind':'命令','files':['java','java.exe']}) != entries['java']:
                        raise ValueError('Java 入口变化')
                    env['JAVA_HOME'] = str(java.resolve().parent.parent)
                    env['PATH'] = str(java.parent) + os.pathsep + env.get('PATH','')
                result = subprocess.run([str(path), *options], timeout=20, env=env,
                                        stdin=subprocess.DEVNULL, capture_output=True)
                output = (result.stdout + result.stderr).decode('utf-8', 'replace').strip()
                if result.returncode or not output:
                    raise ValueError(f'探测失败，退出码 {result.returncode}，请查依赖及专用步骤')
                print(title, output.splitlines()[0][:240])
            else:
                print(title, '入口一致', tool['kind'])
        except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
            print(title, str(exc), file=sys.stderr)
            ok = False
    return 0 if ok else 1


PROBES = {i: ['--version'] for i in (1,4,5,6,8,9,10,13,33,34,35,36,43,44,46,49,51,56,57)}
PROBES.update({45:['-version'],14:['version'], 47:['-version'],48:['version'],50:['-version'],58:['-version'],59:['-version'],64:['-v'],70:['i']})

if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError) as exc:
        sys.exit('未完成。' + str(exc))
