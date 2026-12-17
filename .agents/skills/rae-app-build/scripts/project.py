"""Create or inspect handoff files. Never run project commands or change Git."""
import argparse
from pathlib import Path
import re

FILES = {
    "README.md": ["本方名称与版本", "用途与本方范围", "参考链接", "环境与安装", "启动命令", "样例与预期结果", "测试命令"],
    "PLAN.md": ["功能编号与取舍", "架构与数据流", "依赖及许可", "风险与备用方案", "开发顺序与验收条件"],
    "HANDOFF.md": ["更新日期与负责人", "当前分支与代码版本", "已完成", "未完成及限制", "下一步命令与预期"],
    "ACCEPTANCE.md": ["样本和环境", "逐功能预期与实得", "原版对照范围", "异常与重测", "独立复验及证据路径", "结论与未验证项"],
}


def inspect_project(root, slug, create=False):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", slug):
        raise ValueError("本方标识需为小写字母、数字、下划线或短横线，首位为字母或数字")
    base = root / "02 复刻项目总站"
    project = base / slug
    if not base.is_dir() or base.is_symlink() or project.is_symlink():
        raise ValueError("请从总站根目录运行，禁止链接目录")
    if create:
        project.mkdir(exist_ok=True)
    issues = []
    for name, sections in FILES.items():
        path = project / name
        if path.is_symlink():
            raise ValueError(f"拒绝链接文件 {name}")
        if create:
            try:
                with path.open("x", encoding="utf8") as out:
                    out.write(f"# {slug} · {path.stem}\n")
                    for section in sections:
                        out.write(f"\n## {section}\n\n待填写\n")
            except FileExistsError:
                pass
        if not path.is_file():
            issues.append(f"缺少 {name}")
            continue
        parts = re.split(r"^## (.+)$", path.read_text(encoding="utf8"), flags=re.M)
        values = dict(zip(parts[1::2], parts[2::2]))
        for section in sections:
            value = values.get(section, "").strip()
            if not value or "待填写" in value:
                issues.append(f"{name} 缺少内容 · {section}")
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "check"])
    parser.add_argument("slug")
    args = parser.parse_args()
    try:
        issues = inspect_project(Path.cwd(), args.slug, args.action == "init")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if issues:
        print("\n".join(issues))
        if args.action == "check":
            raise SystemExit(1)
    print("仅检查文档填写情况。代码、产物与业务结果需另验。")
