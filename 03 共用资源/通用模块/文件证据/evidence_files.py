"""Read and fingerprint regular files under a local evidence root."""
import hashlib
from pathlib import Path
import re
import stat


def scoped_path(root: Path, relative: str) -> Path:
    # Also reject Windows drive-relative paths, alternate streams and name aliases.
    if not isinstance(relative, str) or not relative or re.search(r'[\\:\x00-\x1f]', relative):
        raise ValueError('需要正斜线分隔的相对证据路径')
    parts = relative.split('/')
    if any(not part or part in ('.', '..') or part.endswith((' ', '.')) for part in parts):
        raise ValueError('证据路径含空段、上级或别名')
    path = root.joinpath(*parts)
    for entry in (*reversed(path.parents), path):
        try:
            info = entry.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('证据路径经过链接或重解析点')
    return path


def regular_file(root: Path, relative: str) -> Path:
    path = scoped_path(root, relative)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('证据须为普通文件')
    return path


def fingerprint(root: Path, relative: str) -> str:
    with regular_file(root, relative).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def check_reference(root: Path, reference: dict) -> dict:
    if not isinstance(reference, dict) or set(reference) != {'path', 'sha256'}:
        raise ValueError('证据须包含 path 与 sha256')
    expected = reference['sha256']
    if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise ValueError('证据摘要格式无效')
    if fingerprint(root, reference['path']) != expected:
        raise ValueError('文件内容变化，须核原件')
    return dict(reference)
