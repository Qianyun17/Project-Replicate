"""Build the public project navigation without moving existing materials."""
from pathlib import Path
import re
import stat
from unicodedata import normalize
from urllib.parse import quote, unquote, urlsplit

from delivery_scope import PRIVATE_NAMES

SECTIONS = {
    "00 项目管理": ("项目目标、进度和交接", "核对目标、版本及下一步"),
    "01 产品需求": ("范围、流程和功能", "核对原版入口并确认本版功能范围"),
    "02 技术设计": ("设计、依赖和备选方案", "记录已审方案及待验证风险"),
    "03 功能开发": ("功能卡和联调进展", "按已确认功能记录实现进度"),
    "04 程序源码": ("本方源码和入口", "技术验证通过后补入实际源码"),
    "05 测试与验收": ("验收标准和实测结果", "从实际入口验证并记录版本、结果和限制"),
    "06 部署与运行": ("安装条件和启动说明", "核对可用入口和目标运行环境"),
    "07 成品与交付": ("说明、案例和可启动成品", "核对可公开案例、成品入口或源码交付方式"),
}
RELEASE = "07 成品与交付/"
OVERVIEW = RELEASE + "README.md"
LAYOUT_MARK = "<!-- RAE delivery layout 1 -->"
INDEX_START = "<!-- RAE project sections -->"
INDEX_END = "<!-- /RAE project sections -->"
UPLOAD_LINK = "[本次上传与验收情况](本次上传.md)"


def public_names(names):
    return {name for name in names if not PRIVATE_NAMES.search(name)
            and not name.startswith("00 项目管理/执行/")
            and not any(part.startswith(".") for part in name.split("/"))}


def section_note(folder, has_files):
    topic, next_step = SECTIONS[folder]
    text = f"# {folder}\n\n{topic}。\n"
    if not has_files:
        text += f"\n生成本说明时尚无本节可公开的实质资料。下一步是{next_step}。\n"
    if folder + "/" == RELEASE:
        text += ("\n- 说明见本页，有版本记录时另核该版记录。\n- 案例归入 `案例/`。\n"
                 "- 可启动载荷归入 `成品/`，入口以本版实际使用说明为准。\n")
    return text


def generated_overview(body):
    # Match only the complete generated text. Old manually authored payloads stay intact.
    return isinstance(body, str) and any(
        body.replace("\r\n", "\n") == section_note(RELEASE.rstrip("/"), exists) for exists in (True, False)
    )


def delivery_note_path(name):
    return (name.startswith(RELEASE) and "/" not in name[len(RELEASE):]
            and Path(name).suffix.lower() in (".md", ".markdown", ".txt", ".rst"))


def readable_note(body):
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    return any(line.strip() and not re.fullmatch(r"[\s#*_=-]+", line)
               and not line.lstrip().startswith("#") for line in body.splitlines())


def path_key(path):
    return normalize("NFC", path).casefold()


def portable_paths(paths):
    """Check each component and detect collisions between files and directories."""
    seen = {}
    for path in paths:
        parts = path.split("/")
        for index, part in enumerate(parts):
            if (not part or part in (".", "..") or part.endswith((" ", "."))
                    or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', part)
                    or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])",
                                    part.split(".")[0].rstrip(" "))):
                raise ValueError("跨平台路径待核：" + path)
            prefix = "/".join(parts[:index + 1])
            value = (prefix, index == len(parts) - 1)
            if seen.setdefault(path_key(prefix), value) != value:
                raise ValueError("跨平台路径冲突：" + path)


def safe_regular(root, path):
    current = root
    for component in path.relative_to(root).parts:
        current /= component
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("保留原路径，待核重定向：" + current.relative_to(root).as_posix())
        if not (stat.S_ISREG(info.st_mode) if current == path else stat.S_ISDIR(info.st_mode)):
            raise ValueError("保留原路径，待核文件类型：" + current.relative_to(root).as_posix())


def replace_index(body, index):
    if INDEX_START not in body and INDEX_END not in body:
        return body + ("\n\n" if body else "") + index + "\n"
    head, _, rest = body.partition(INDEX_START)
    _, end, tail = rest.partition(INDEX_END)
    if not end or INDEX_END in head or INDEX_START in rest or INDEX_END in tail:
        raise ValueError("README 的分节索引标记冲突，保留手写说明并核对")
    return head + index + tail


def prepare(root, approved, *, initial_readme="", initial=False, upload=False, delivery_notes=()):
    """Use only approved file names. Existing section notes are kept byte for byte."""
    paths = public_names(approved)
    delivery_notes = sorted(paths.intersection(delivery_notes))
    changes = {}
    warnings = []
    try:
        portable_paths(paths)
    except ValueError as error:
        warnings.append(str(error))
    rows = [INDEX_START, "## 项目目录", ""]
    for folder, (_, next_step) in SECTIONS.items():
        section = f"{folder}/README.md"
        files = sorted(name for name in paths if name.startswith(folder + "/") and name != section)
        try:
            peers = {name for name in paths if path_key(name.split("/")[0]) == path_key(folder)}
            portable_paths(peers | {section})
            if section == OVERVIEW and delivery_notes:
                files = list(dict.fromkeys([*delivery_notes, *files]))
            elif section == OVERVIEW or not files:
                note = root / section
                safe_regular(root, note)
                if not note.exists():
                    text = section_note(folder, bool(files))
                    if section == OVERVIEW and initial:
                        text += "\n" + LAYOUT_MARK + "\n"
                    changes[section] = text
                if section in paths or section in changes:
                    files.insert(0, section)
                else:
                    warnings.append("分节说明未纳入已审暂存材料：" + section)
        except ValueError as error:
            warnings.append(str(error))
            files = []
        links = "、".join(
            f"[{Path(name).name.replace('[', '&#91;').replace(']', '&#93;')}]({quote(name)})"
            for name in files[:3]
        )
        detail = links or f"资料待核。下一步是{next_step}。"
        rows.append(f"- **{folder}** · {detail}")
    rows.append(INDEX_END)
    readme = root / "README.md"
    safe_regular(root, readme)
    body = readme.read_bytes().decode("utf-8") if readme.exists() else (initial_readme or "# " + root.name)
    formatted = replace_index(body, "\n".join(rows))
    if upload and UPLOAD_LINK not in formatted and not any(
        f"]({prefix}{name})" in formatted for prefix in ("", "./")
        for name in ("本次上传.md", quote("本次上传.md"))
    ):
        title, line, rest = formatted.partition("\n")
        formatted = title + "\n\n" + UPLOAD_LINK + "\n" + (line + rest if line else "")
    if formatted != body or not readme.exists():
        changes["README.md"] = formatted
    for name, content in changes.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name == "README.md":
            path.write_bytes(content.encode("utf8"))
        else:
            with path.open("x", encoding="utf8", newline="\n") as note:
                note.write(content)
    return list(changes), list(dict.fromkeys(warnings))


def missing_sections(names):
    return [folder for folder in SECTIONS if not any(name.startswith(folder + "/") for name in names)]


def layout_gaps(files, readme, delivery_notes):
    """Check public, nonempty Git files and project-relative README navigation."""
    files = public_names(files)
    body = re.sub(r"<!--.*?-->|^([~`]{3,}).*?^\1[ \t]*$", "", readme, flags=re.S | re.M)
    links = set()
    for link in re.findall(r"(?<!!)\[[^\]\n]+\]\(<?([^)>\n]+)>?\)", body):
        try:
            url = urlsplit(link.strip())
        except ValueError:
            continue
        target = unquote(url.path).removeprefix("./").rstrip("/")
        if not url.scheme and not url.netloc and target and not target.startswith("/") and (
            target in files or any(name.startswith(target + "/") for name in files)
        ):
            links.add(target)
    missing = missing_sections(files)
    unlinked = [folder for folder in SECTIONS if folder not in missing
                and not any(link == folder or link.startswith(folder + "/") for link in links)]
    return missing, unlinked, not files.intersection(delivery_notes)
