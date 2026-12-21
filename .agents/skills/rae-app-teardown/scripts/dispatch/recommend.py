"""Recommend without opening named inputs, or compare explicitly reviewed exports."""
import argparse
import json
import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from dispatch import compare, plan

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('question', nargs='?')
    parser.add_argument('names', nargs='*')
    parser.add_argument('--compare', nargs=2, metavar=('ORIGINAL', 'CANDIDATE'))
    args = parser.parse_args()
    if args.compare:
        if args.question is not None:
            parser.error('请将推荐与对照分开调用')
        try:
            report = compare(*args.compare)
        except ImportError as exc:
            report = {'状态': '依赖缺失或不可用，未完成对照', '依赖': exc.name}
        except Exception as exc:
            report = {'状态': '对照失败，核对格式、内容与路径', '类型': type(exc).__name__}
        code = 0 if report.get('match') else 1 if 'match' in report else 2
    else:
        if not args.question:
            parser.error('请说明需要解决的问题')
        cards = plan(args.question, names=args.names)
        report = {'状态': '仅推荐' if cards else '未匹配，交中控判断',
                  '已执行': False, '候选': cards}
        code = 0
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
