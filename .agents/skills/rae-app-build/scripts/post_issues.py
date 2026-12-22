"""Read-only issue handoff for one project. Return metadata, never private notes."""

import importlib.util
from pathlib import Path
import sqlite3


def _read_system_archive(workflow, root, gaps):
    folder = root / workflow.SYSTEM_FOLDER
    try:
        workflow.check_public_path(root, folder)
        paths = sorted(folder.iterdir()) if folder.exists() else []
    except (OSError, ValueError):
        gaps.append(dict(code='invalid_system_archive'))
        return {}
    records = {}
    for path in paths:
        if workflow.ISSUE_ID.fullmatch(path.name):
            try:
                records[path.name] = workflow.public_system_history(root, path.name)
            except (OSError, ValueError):
                gaps.append(dict(code='invalid_system_archive', id=path.name))
    unlinked = sum(record['association'] == 'unverified' for record in records.values())
    if unlinked:
        gaps.append(dict(code='unattributed_system_history', count=unlinked))
    return records


def inspect_project(root: Path, name: str) -> dict:
    """Inspect 04, linked 05 system snapshots, and the project's local issue states."""
    source = Path(__file__).resolve().parents[4] / '00 工作台/系统配置/issue_workflow.py'
    spec = importlib.util.spec_from_file_location('post_issue_workflow', source)
    workflow = importlib.util.module_from_spec(spec)
    # Loading trusted code by path must not leave a bytecode cache.
    exec(compile(source.read_bytes(), str(source), 'exec'), workflow.__dict__)

    root = Path(root).resolve()
    result = dict(project=name, state='unknown_invalid', issues=[], legacy_paths=[],
                  local_issues=[], system_issues=[], gaps=[])
    gaps = result['gaps']
    try:
        workflow.public_project_folder(root, name)
    except ValueError:
        gaps.append(dict(code='invalid_project_name'))
        return result
    try:
        public = workflow.public_list(root, name)
        result.update(state=public['state'], issues=public['issues'], legacy_paths=public['legacy_paths'])
        if public['state'] == 'unknown_missing_index':
            gaps.append(dict(code='missing_product_index'))
        if public['legacy_paths']:
            gaps.append(dict(code='legacy_product_history'))
    except (OSError, ValueError, RecursionError):
        gaps.append(dict(code='invalid_product_archive'))

    system = _read_system_archive(workflow, root, gaps)
    result['system_issues'] = [record for record in system.values() if record['project'] == name]
    published = {row['id']: row['revision'] for row in result['issues']}
    published.update((row['id'], row['public_revision']) for row in result['system_issues'])

    try:
        local = workflow.status(root, name)
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, RecursionError):
        gaps.append(dict(code='local_ledger_unavailable'))
        return result

    for row in local:
        issue = {key: row[key] for key in ('id', 'revision', 'state', 'status_label', 'attention')}
        issue['category'] = row.get('category', '未分类')
        if issue['category'] == '体系问题':
            archived = system.get(issue['id'])
            if archived is None or archived['project'] is None:
                entry = {**issue, 'association': 'local_only', 'public_revisions': [], 'public_revision': None}
                if archived is not None:
                    entry.update(public_revisions=archived['public_revisions'],
                                 public_revision=archived['public_revision'])
                    gaps.append(dict(code='system_project_unverified', id=issue['id']))
                    if archived['public_revision'] is not None:
                        published[issue['id']] = archived['public_revision']
                result['system_issues'].append(entry)
            elif archived['project'] != name:
                gaps.append(dict(code='system_project_mismatch', id=issue['id']))
        if issue['category'] not in ('体系问题', '复刻问题'):
            gaps.append(dict(code='category_unverified', id=issue['id']))
        else:
            revision = published.get(issue['id'])
            issue['public_revision'] = revision
            if revision is None or revision < issue['revision']:
                gaps.append(dict(code='public_revision_pending', id=issue['id']))
            elif revision > issue['revision']:
                gaps.append(dict(code='local_revision_behind', id=issue['id']))
        if not row['evidence'] or not row['evidence_current']:
            gaps.append(dict(code='evidence_unverified', id=issue['id']))
        if row['state'] != 'closed':
            gaps.append(dict(code='resolution_pending', id=issue['id']))
        result['local_issues'].append(issue)
    return result
