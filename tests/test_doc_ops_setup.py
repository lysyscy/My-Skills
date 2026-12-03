import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from setup_fixture import git, put


SKILL = Path(__file__).resolve().parents[1] / 'skills/setup-solo-workflow'
SCRIPTS = SKILL / 'scripts'
TASK = """---
id: setup-project
kind: ticket
status: open
parent: null
children: []
blocked_by: []
worktree: null
worktree_state: null
managed_runs: []
remaining_acceptance: ["Run one user path"]
next_step: Review the fixture
updated_at: 2026-01-01T12:00:00+00:00
---
# Set up project
"""


@unittest.skipUnless(sys.platform == 'win32', 'Windows process inspection')
class DocOpsProcessTests(unittest.TestCase):
    def test_process_references_match_extended_length_paths_at_path_boundaries(self):
        with patch.object(sys, 'path', [str(SCRIPTS), *sys.path]):
            from doc_ops.processes import process_references

        for path, extended in (
            (Path(r'C:\Sample Worktrees\Feature'), r'\\?\c:\sample worktrees\FEATURE'),
            (Path(r'\\Server\Share\Feature'), r'\\?\unc\server\SHARE\FEATURE'),
        ):
            forward_slashes = extended.replace('\\', '/')
            commands = (
                f'worker.exe "{path}"',
                f'worker.exe --root="{extended}"',
                f'worker.exe "{forward_slashes}/docs\\test.py"',
                f'worker.exe "--root={extended}"',
                f'powershell.exe -Command "Set-Location {path}"',
                f'powershell.exe -Command "Set-Location {extended}"',
                f'worker.exe "--build.root={extended}"',
                f'worker.exe "{extended}-2\\docs"',
                f'worker.exe "{path}-2\\docs"',
                f'worker.exe "{extended} 2\\docs"',
                f'worker.exe "--root={extended} 2\\docs"',
                f'worker.exe "--build.root={extended} 2\\docs"',
                f'worker.exe "{extended};old\\docs"',
            )
            processes = [
                {'ProcessId': pid, 'Name': 'worker.exe', 'CommandLine': command}
                for pid, command in enumerate(commands, start=1)
            ]
            output = subprocess.CompletedProcess([], 0, stdout=json.dumps(processes))
            for candidate in (path, Path(extended)):
                with self.subTest(candidate=str(candidate)), patch.object(subprocess, 'run', return_value=output):
                    report = process_references([candidate])
                    self.assertTrue(report['checked'], report)
                    self.assertEqual([match['pid'] for match in report['matches']], [1, 2, 3, 4, 5, 6, 7])


class DocOpsSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name).resolve()
        self.repo = self.workspace / 'sample checkout'
        self.repo.mkdir()
        git(self.repo, 'init', '-q', '-b', 'main')
        git(self.repo, 'config', 'user.name', 'Fixture')
        git(self.repo, 'config', 'user.email', 'fixture@example.invalid')
        self.config_path = self.repo / 'doc-ops.json'
        self.config = json.loads((SKILL / 'templates/doc-ops.config.example.json').read_bytes())
        self.config['git']['worktree_root'] = '../checkouts'
        self.write_config()
        self.entrypoint = SCRIPTS / 'doc_ops.py'
        put(self.repo, 'docs/status.md', '# Status\n\n' + self.config['entry']['view_start'] + '\n'
            + self.config['entry']['view_end'] + '\n\n## Maintained by hand\n\nKeep this section.\n')
        put(self.repo, 'docs/tasks/setup-project.md', TASK)
        put(self.repo, '.gitignore', '/.artifacts/\n/preview/\n')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-qm', 'Fixture baseline')

    def write_config(self):
        self.config_path.write_text(json.dumps(self.config), encoding='utf-8')

    def python(self, script, *arguments, code=0):
        result = subprocess.run(
            [sys.executable, '-X', 'utf8', str(script), *map(str, arguments)],
            cwd=self.workspace, capture_output=True, encoding='utf-8', check=False,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def doc_ops(self, command, *args, code=0):
        return self.python(self.entrypoint, command, '--root', self.repo, '--config', self.config_path,
                           *args, code=code)

    def remote(self):
        origin = self.workspace / 'remote.git'
        git(self.workspace, 'init', '-q', '--bare', str(origin))
        git(self.repo, 'remote', 'add', 'origin', str(origin))
        git(self.repo, 'push', '-q', 'origin', 'main')
        return origin

    def declare_tree(self):
        self.remote()
        path = self.workspace / 'checkouts' / 'feature'
        git(self.repo, 'worktree', 'add', '-qb', 'feature', str(path))
        git(self.repo, 'push', '-q', 'origin', 'feature')
        self.config['closeout']['worktrees'] = [dict(
            id='feature', state='retiring', branch='feature', label='Feature', reason='Merged',
            head=git(path, 'rev-parse', 'HEAD'), consumers_checked=True, thread_bindings=[],
        )]
        self.write_config()
        return path

    def prune_worktree(self, path):
        detached = self.workspace / 'detached'
        path.rename(detached)
        git(self.repo, 'worktree', 'prune', '--expire=now')
        detached.rename(path)

    def test_release_free_view_refresh_and_install_are_repeatable(self):
        deployer = SCRIPTS / 'deploy_workflow_tools.py'
        args = ['--project', self.repo, '--revision', 'a' * 40, '--module', 'doc-ops']
        self.assertTrue(self.python(deployer, *args)['changed'])
        self.assertFalse((self.repo / 'tools').exists())
        self.assertTrue(self.python(deployer, *args, '--apply')['changed'])
        self.assertFalse(self.python(deployer, *args, '--apply')['changed'])
        self.entrypoint = self.repo / 'tools/audit/doc_ops.py'
        self.assertFalse((self.repo / 'tools/audit/directory_audit.py').exists())
        self.assertEqual(self.doc_ops('check', code=1)['diagnostics'][0]['code'], 'ACTIVE_VIEW_DRIFT')
        report = self.doc_ops('refresh')
        self.assertEqual((report['task_count'], report['release_count'], report['changed']), (1, 0, True))
        status = (self.repo / 'docs/status.md').read_text(encoding='utf-8')
        self.assertIn('[Set up project](tasks/setup-project.md)', status)
        self.assertIn('Keep this section.', status)
        self.assertFalse(self.doc_ops('refresh')['changed'])
        self.assertTrue(self.doc_ops('check')['ok'])
        self.assertFalse((self.entrypoint.parent / 'doc_ops/__pycache__').exists())
        self.entrypoint.write_text('unique local edits', encoding='utf-8')
        refused = subprocess.run(
            [sys.executable, str(deployer), *map(str, args), '--apply'],
            cwd=self.workspace, capture_output=True, encoding='utf-8', check=False,
        )
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn('preserve local edits', refused.stderr)
        self.assertEqual(self.entrypoint.read_text(encoding='utf-8'), 'unique local edits')

    def test_links_catch_tracked_to_untracked(self):
        put(self.repo, 'docs/tasks/setup-project.md', TASK + '\n[Local draft](draft.md)\n')
        put(self.repo, 'docs/tasks/draft.md', '# Draft\n')
        report = self.doc_ops('links', code=1)
        self.assertEqual([(entry['code'], entry['target']) for entry in report['diagnostics']],
                         [('LINK_UNTRACKED_TARGET', 'docs/tasks/draft.md')])
        git(self.repo, 'add', 'docs/tasks/draft.md')
        self.assertTrue(self.doc_ops('links')['ok'])

    def test_configured_release_table_can_distinguish_same_commit_receipts(self):
        entry = self.config['entry']
        entry.update(release_sources=[{'glob': '.artifacts/*/receipt.json', 'run_id_parent': 0}],
                     release_verified={'loaded': True}, release_fields=dict(
                         action='action', product_commit='commit', pid='listener.pid', finished_at='finished',
                     ), release_actions=['restart'], release_limit=2, release_heading='## Releases',
                     release_history_note='Older receipts stay with the deployment owner.', utc_offset_minutes=0)
        self.write_config()
        path = self.repo / 'docs/status.md'
        path.write_text(path.read_text(encoding='utf-8').replace(self.config['entry']['view_start'],
                        '## Releases\n\nPrevious contents\n\n' + entry['view_start']), encoding='utf-8')
        for ordinal in (1, 2):
            put(self.repo, f'.artifacts/run-{ordinal}/receipt.json', json.dumps({
                'loaded': True, 'action': 'restart', 'commit': 'b' * 40,
                'listener': {'pid': 100 + ordinal}, 'finished': f'2026-01-0{ordinal}T00:00:00+00:00',
            }))
        self.assertEqual(self.doc_ops('refresh')['release_count'], 2)
        status = path.read_text(encoding='utf-8')
        self.assertLess(status.index('`run-2`'), status.index('`run-1`'))
        self.assertIn('| 102 |', status)
        self.assertTrue(self.doc_ops('check')['ok'])

    def test_preview_source_and_legacy_fallback_block_retirement(self):
        path = self.declare_tree()
        self.config['closeout']['preview_registries'] = ['preview/current.json']
        self.write_config()
        process = {'pid': 19, 'created': 'fixture'}
        unowned = self.workspace / 'unowned'
        unowned.mkdir()
        owner = self.repo / 'preview/owner.json'
        current = 'preview/current.json'
        put(self.repo, 'preview/owner.json', json.dumps({'source_root': str(path), 'process': process}))
        for record, expected in (
            ({'source_root': str(path), 'owner_path': str(self.repo)}, 'WORKTREE_PREVIEW_REGISTERED'),
            ({'source_root': str(path / 'docs')}, 'WORKTREE_PREVIEW_REGISTERED'),
            ({'source_root': str(unowned)}, 'WORKTREE_PREVIEW_SOURCE_UNCONFIRMED'),
            ({'owner_path': str(owner), 'process': process}, 'WORKTREE_PREVIEW_REGISTERED'),
            ({'owner_path': str(owner), 'process': {'pid': 20}}, 'WORKTREE_PREVIEW_SOURCE_UNCONFIRMED'),
            ({'owner_path': 'relative/receipt.json'}, 'WORKTREE_PREVIEW_SOURCE_UNCONFIRMED'),
        ):
            with self.subTest(record=record):
                put(self.repo, current, json.dumps(record))
                plan = self.doc_ops('closeout-plan')
                self.assertEqual(plan['actions'], [])
                self.assertIn(expected, plan['blocked'][0]['reasons'])
        put(self.repo, current, json.dumps({'source_root': str(self.repo / 'docs'), 'owner_path': str(path)}))
        self.assertEqual(self.doc_ops('closeout-plan')['actions'][0]['kind'], 'retire_worktree')

    @unittest.skipUnless(os.name == 'nt', 'Windows extended-length paths')
    def test_extended_length_preview_in_primary_checkout_allows_retirement(self):
        self.declare_tree()
        current = 'preview/current.json'
        owner = 'preview/owner.json'
        self.config['closeout']['preview_registries'] = [current]
        self.write_config()
        put(self.repo, current, json.dumps({'source_root': '\\\\?\\' + str(self.repo / 'docs')}))

        report = self.doc_ops('closeout-plan')
        self.assertEqual(report['blocked'], [])
        self.assertEqual([item['id'] for item in report['actions']], ['feature'])

        put(self.repo, owner, json.dumps({'source_root': str(self.repo / 'docs'), 'process': 42}))
        put(self.repo, current, json.dumps({'owner_path': '\\\\?\\' + str(self.repo / owner), 'process': 42}))
        owner_report = self.doc_ops('closeout-plan')
        self.assertEqual(owner_report['blocked'], [])
        self.assertEqual([item['id'] for item in owner_report['actions']], ['feature'])

        volume_rel = 'Volume{00000000-0000-0000-0000-000000000000}/preview/owner.json'
        put(self.repo, volume_rel, json.dumps({'source_root': str(self.repo / 'docs'), 'process': 42}))
        put(self.repo, current, json.dumps({'owner_path': '\\\\?\\' + volume_rel.replace('/', '\\'), 'process': 42}))
        volume_report = self.doc_ops('closeout-plan')
        self.assertEqual(volume_report['actions'], [])
        self.assertIn('WORKTREE_PREVIEW_SOURCE_UNCONFIRMED', volume_report['blocked'][0]['reasons'])

    def test_closeout_stale_plan_apply_and_idempotency_without_releases(self):
        path = self.declare_tree()
        first = self.workspace / 'first.json'
        self.assertEqual(self.doc_ops('closeout-plan', '--out', first)['actions'][0]['kind'], 'retire_worktree')
        detail = path / 'unsaved.txt'
        detail.write_text('fixture', encoding='utf-8')
        refused = self.doc_ops('closeout-apply', '--plan', first, code=1)
        self.assertEqual(refused['diagnostics'][0]['code'], 'PLAN_STALE')
        self.assertEqual(detail.read_text(encoding='utf-8'), 'fixture')
        detail.unlink()
        applied = self.doc_ops('closeout-apply', '--plan', first)
        self.assertEqual(applied['applied'][0]['id'], 'feature')
        self.assertFalse(path.exists())
        self.assertEqual(git(self.repo, 'branch', '--list', 'feature'), '')
        self.assertEqual(git(self.repo, 'ls-remote', 'origin', 'refs/heads/feature'), '')
        second = self.workspace / 'second.json'
        self.assertEqual(self.doc_ops('closeout-plan', '--out', second)['actions'], [])
        self.assertEqual(self.doc_ops('closeout-apply', '--plan', second)['applied'], [])

    def test_strict_closeout_reports_unknown_disk_content_and_allows_in_use_tree(self):
        path = self.declare_tree()
        self.config['closeout']['worktrees'][0]['state'] = 'in-use'
        self.write_config()
        self.assertEqual(self.doc_ops('closeout-plan', '--strict')['actions'], [])

        unknown = path.parent / 'unknown'
        put(unknown, 'unique.txt', 'unregistered evidence')
        evidence = unknown / 'unique.txt'
        report = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertEqual(report['actions'], [])
        self.assertEqual([item['id'] for item in report['disk_orphans']], [unknown.name])
        plan = self.workspace / 'unknown.json'
        self.doc_ops('closeout-plan', '--out', plan)
        self.assertEqual(self.doc_ops('closeout-apply', '--plan', plan)['applied'], [])
        self.assertEqual(evidence.read_text(encoding='utf-8'), 'unregistered evidence')
        self.assertIn(str(path).replace('\\', '/'), git(self.repo, 'worktree', 'list', '--porcelain'))

    def test_strict_closeout_reports_evidence_in_registered_worktree_without_owner(self):
        path = self.declare_tree()
        self.config['closeout']['worktrees'] = []
        self.write_config()
        area = path / '.artifacts/runs'
        runtime = SCRIPTS / 'artifact_lifecycle.py'
        self.python(runtime, 'enroll', '--root', area, '--project', path)
        self.python(runtime, 'register', '--root', area, '--group', 'local-proof', '--kind', 'evidence',
                    '--owner', 'fixture', '--reason', 'acceptance evidence')

        report = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertEqual(report['actions'], [])
        self.assertEqual(report['disk_orphans'], [])
        item, = report['review']
        self.assertEqual((item['id'], item['reason']), (path.name, 'unknown-worktree-ownership'))
        self.assertEqual(item['protected_runs'], [{
            'code': 'WORKTREE_LOCAL_RUN_RETAINED', 'run_id': 'local-proof', 'state': 'active',
            'expires_at': None, 'record': str(area / 'local-proof/run.json'),
        }])

    def test_closeout_apply_rejects_incomplete_strict_plan(self):
        path = self.declare_tree()
        plan = self.workspace / 'incomplete.json'
        strict = self.doc_ops('closeout-plan', '--strict', '--out', plan, code=1)
        self.assertFalse(strict['ok'])
        self.assertEqual([item['id'] for item in strict['actions']], ['feature'])

        refused = self.doc_ops('closeout-apply', '--plan', plan, code=1)
        self.assertEqual(refused['diagnostics'][0]['code'], 'PLAN_STALE')
        self.assertEqual(refused['applied'], [])
        self.assertTrue(path.is_dir())
        self.assertEqual(git(self.repo, 'show-ref', '--verify', '--hash', 'refs/heads/feature'),
                         self.config['closeout']['worktrees'][0]['head'])
        self.assertTrue(git(self.repo, 'ls-remote', 'origin', 'refs/heads/feature'))

    def test_strict_closeout_checks_unfinished_declaration_after_retirement(self):
        self.declare_tree()
        plan = self.workspace / 'approved.json'
        self.doc_ops('closeout-plan', '--out', plan)
        self.doc_ops('closeout-apply', '--plan', plan)
        self.config['closeout']['worktrees'][0].update(
            consumers_checked=False, thread_bindings=[{'id': 'thread-1', 'state': 'active'}],
        )
        self.write_config()
        put(self.repo, 'docs/tasks/setup-project.md', TASK.replace(
            'worktree: null\nworktree_state: null', 'worktree: feature\nworktree_state: retiring\nbranch: feature',
        ))

        report = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertFalse(report['ok'])
        self.assertEqual(report['actions'], [])
        self.assertEqual(report['blocked'], [{
            'id': 'feature',
            'reasons': ['CONSUMERS_UNCONFIRMED', 'TASK_OR_WORKTREE_RETAINED', 'THREAD_UNSETTLED'],
            'finalizers': [
                {'code': 'TASK_OR_WORKTREE_RETAINED', 'state': 'retiring', 'tasks': ['setup-project']},
                {'code': 'THREAD_UNSETTLED', 'bindings': ['thread-1']},
                {'code': 'CONSUMERS_UNCONFIRMED'},
            ],
        }])

    def test_strict_closeout_checks_already_absent_retired_declaration(self):
        path = self.declare_tree()
        plan = self.workspace / 'approved.json'
        self.doc_ops('closeout-plan', '--out', plan)
        self.doc_ops('closeout-apply', '--plan', plan)
        self.assertFalse(path.exists())
        self.assertEqual(git(self.repo, 'branch', '--list', 'feature'), '')
        self.assertEqual(git(self.repo, 'ls-remote', 'origin', 'refs/heads/feature'), '')

        declaration = self.config['closeout']['worktrees'][0]
        declaration.update(state='retired', consumers_checked=False,
                           thread_bindings=[{'id': 'thread-1', 'state': 'active'}])
        self.write_config()
        report = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertFalse(report['ok'])
        self.assertEqual(report['actions'], [])
        self.assertEqual(report['blocked'], [{
            'id': 'feature',
            'reasons': ['CONSUMERS_UNCONFIRMED', 'THREAD_UNSETTLED'],
            'finalizers': [
                {'code': 'THREAD_UNSETTLED', 'bindings': ['thread-1']},
                {'code': 'CONSUMERS_UNCONFIRMED'},
            ],
        }])

        declaration.update(consumers_checked=True, thread_bindings=[{'id': 'thread-1', 'state': 'settled'}])
        self.write_config()
        report = self.doc_ops('closeout-plan', '--strict')
        self.assertEqual(report['actions'], [])
        self.assertEqual(report['worktrees'][0]['disposition'], 'already_absent')

    def test_closeout_rejects_unconfigured_remote_and_supports_local_only(self):
        self.config['git']['remote'] = 'missing'
        self.write_config()
        strict = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertIn('missing', strict['remote_error'] or '')
        self.assertEqual((strict['actions'], strict['blocked'], strict['review']), ([], [], []))

        self.declare_tree()
        blocked = self.doc_ops('closeout-plan')
        self.assertIn('missing', blocked['remote_error'] or '')
        self.assertEqual(blocked['actions'], [])
        self.assertIn('REMOTE_BRANCH_UNCONFIRMED', blocked['blocked'][0]['reasons'])

        for remote in (None, ''):
            with self.subTest(remote=remote):
                self.config['git'].pop('remote', None)
                if remote is not None:
                    self.config['git']['remote'] = remote
                self.write_config()
                report = self.doc_ops('closeout-plan')
                self.assertIsNone(report['remote_error'])
                action, = report['actions']
                self.assertEqual(action['id'], 'feature')
                self.assertIsNone(action['proof']['remote_branch_tip'])

    def test_orphan_rejects_crlf_for_git_auto_binary_content(self):
        git(self.repo, 'config', 'core.autocrlf', 'true')
        put(self.repo, '.gitattributes', 'control.dat !text !eol\n')
        content = b'\x01\x02\n'
        (self.repo / 'control.dat').write_bytes(content)
        git(self.repo, 'add', '.gitattributes', 'control.dat')
        git(self.repo, 'commit', '-qm', 'Save auto-detected binary content')
        path = self.declare_tree()
        control = path / 'control.dat'
        self.assertEqual(control.read_bytes(), content)
        self.assertIn(b'\r\n', (path / 'docs/status.md').read_bytes())
        self.prune_worktree(path)
        self.assertEqual([item['id'] for item in self.doc_ops('closeout-plan')['actions']], ['feature'])

        changed = content.replace(b'\n', b'\r\n')
        control.write_bytes(changed)
        report = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertEqual(report['actions'], [])
        self.assertIn('ORPHAN_CONTENT_UNCONFIRMED', report['blocked'][0]['reasons'])
        self.assertEqual(control.read_bytes(), changed)

    def test_orphan_accepts_non_utf8_crlf_from_pinned_git_checkout(self):
        git(self.repo, 'config', 'core.autocrlf', 'false')
        (self.repo / '.gitattributes').write_bytes(b'notes.txt text eol=crlf\n')
        (self.repo / 'notes.txt').write_bytes(b'caf\xe9\n')
        git(self.repo, 'add', '.gitattributes', 'notes.txt')
        git(self.repo, 'commit', '-qm', 'Save Windows-1252 text')
        path = self.declare_tree()
        self.assertEqual((path / 'notes.txt').read_bytes(), b'caf\xe9\r\n')
        self.prune_worktree(path)

        plan = self.workspace / 'approved.json'
        report = self.doc_ops('closeout-plan', '--out', plan)
        self.assertEqual(report['blocked'], [])
        self.assertEqual([item['id'] for item in report['actions']], ['feature'])
        self.doc_ops('closeout-apply', '--plan', plan)
        self.assertFalse(path.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows read-only file attributes')
    def test_orphan_preserves_read_only_hard_link_outside_worktree(self):
        path = self.declare_tree()
        self.prune_worktree(path)
        entry = path / 'docs/status.md'
        content = entry.read_bytes()
        external = self.workspace / 'retained-status.md'
        os.link(entry, external)
        self.addCleanup(external.chmod, stat.S_IWRITE)
        entry.chmod(stat.S_IREAD)
        self.assertEqual(entry.lstat().st_nlink, 2)
        self.assertTrue(external.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)

        plan = self.workspace / 'approved.json'
        self.doc_ops('closeout-plan', '--out', plan)
        report = self.doc_ops('closeout-apply', '--plan', plan, code=1)
        self.assertEqual(report['diagnostics'][0]['code'], 'APPLY_STEP_FAILED')
        self.assertIn('hard link', report['diagnostics'][0]['detail'])
        self.assertEqual(entry.read_bytes(), content)
        self.assertEqual(external.read_bytes(), content)
        self.assertTrue(external.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
        self.assertTrue(git(self.repo, 'branch', '--list', 'feature'))

    def test_closeout_resumes_after_git_prune_and_preserves_new_local_content(self):
        path = self.declare_tree()
        self.doc_ops('closeout-plan', '--strict', code=1)
        self.prune_worktree(path)
        self.assertNotIn(str(path).replace('\\', '/'), git(self.repo, 'worktree', 'list', '--porcelain'))
        self.assertTrue(git(self.repo, 'branch', '--list', 'feature'))

        plan = self.workspace / 'resume.json'
        report = self.doc_ops('closeout-plan', '--out', plan)
        self.assertEqual([item['id'] for item in report['disk_orphans']], ['feature'])
        self.assertEqual([item['id'] for item in report['actions']], ['feature'])
        put(path, 'new-evidence.txt', 'appeared after approval')
        evidence = path / 'new-evidence.txt'
        refused = self.doc_ops('closeout-apply', '--plan', plan, code=1)
        self.assertEqual(refused['diagnostics'][0]['code'], 'PLAN_STALE')
        self.assertEqual(self.doc_ops('closeout-plan', '--strict', code=1)['actions'], [])
        self.assertEqual(evidence.read_text(encoding='utf-8'), 'appeared after approval')
        evidence.unlink()

        if os.name == 'nt':
            (path / 'docs/status.md').chmod(stat.S_IREAD)
        retry = self.workspace / 'retry.json'
        self.doc_ops('closeout-plan', '--out', retry)
        applied, = self.doc_ops('closeout-apply', '--plan', retry)['applied']
        self.assertEqual(applied['id'], 'feature')
        self.assertEqual(applied['steps'][0], {'step': 'remove_disk_orphan', 'path': str(path)})
        self.assertFalse(path.exists())
        self.assertEqual(git(self.repo, 'branch', '--list', 'feature'), '')
        self.assertEqual(git(self.repo, 'ls-remote', 'origin', 'refs/heads/feature'), '')
        self.assertEqual(git(self.repo, 'for-each-ref', 'refs/remotes/origin/feature'), '')
        empty = self.workspace / 'empty.json'
        final = self.doc_ops('closeout-plan', '--strict', '--out', empty)
        self.assertEqual((final['actions'], final['disk_orphans']), ([], []))
        self.assertEqual(self.doc_ops('closeout-apply', '--plan', empty)['applied'], [])

    def test_local_retirement_requires_remote_base_only_when_remote_branch_exists(self):
        path = self.declare_tree()
        original = git(self.repo, 'rev-parse', 'refs/heads/main')
        put(path, 'included.txt', 'merged locally')
        git(path, 'add', 'included.txt')
        git(path, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'Feature')
        git(self.repo, 'merge', '--ff-only', 'feature')
        git(self.repo, 'push', '-q', 'origin', 'feature')
        self.config['closeout']['worktrees'][0]['head'] = git(path, 'rev-parse', 'HEAD')
        self.write_config()
        report = self.doc_ops('closeout-plan')
        self.assertEqual(report['actions'], [])
        self.assertIn('HEAD_NOT_IN_BOTH_MAINLINES', report['blocked'][0]['reasons'])

        git(self.repo, 'push', '-q', 'origin', ':feature')
        plan = self.workspace / 'local-only.json'
        self.assertEqual([item['id'] for item in self.doc_ops('closeout-plan', '--out', plan)['actions']], ['feature'])
        self.doc_ops('closeout-apply', '--plan', plan)
        self.assertFalse(path.exists())
        self.assertEqual(git(self.repo, 'branch', '--list', 'feature'), '')
        self.assertEqual(git(self.repo, 'ls-remote', 'origin', 'refs/heads/main').split()[0], original)

    def test_configured_worktree_run_location_survives_retirement_attempt(self):
        path = self.declare_tree()
        relative = '.artifacts/local-evidence'
        area = path / relative
        runtime = SCRIPTS / 'artifact_lifecycle.py'
        self.config['closeout']['runs'] = dict(root=relative, retention_days=30)
        self.write_config()
        self.python(runtime, 'enroll', '--root', area, '--project', path)
        for run in ('unexpired', 'held'):
            self.python(runtime, 'register', '--root', area, '--group', run, '--kind', 'evidence',
                        '--owner', 'fixture', '--reason', 'acceptance evidence')
            put(area, f'{run}/proof.txt', run)
            self.python(runtime, 'close', '--root', area, '--group', run)
        self.python(runtime, 'hold', '--root', area, '--group', 'held', '--reason', 'still needed',
                    '--condition', 'acceptance recheck')
        held = area / 'held/run.json'
        metadata = json.loads(held.read_bytes())
        metadata['expires_at'] = '2000-01-01T00:00:00+00:00'
        held.write_text(json.dumps(metadata), encoding='utf-8')

        self.prune_worktree(path)
        strict = self.doc_ops('closeout-plan', '--strict', code=1)
        self.assertEqual(strict['actions'], [])
        retained = {item['run_id'] for item in strict['blocked'][0]['finalizers'] if 'run_id' in item}
        self.assertEqual(retained, {'unexpired', 'held'})
        plan = self.workspace / 'retained.json'
        self.doc_ops('closeout-plan', '--out', plan)
        self.assertEqual(self.doc_ops('closeout-apply', '--plan', plan)['applied'], [])
        for run in ('unexpired', 'held'):
            self.assertEqual((area / run / 'proof.txt').read_text(encoding='utf-8'), run)

    def test_configured_project_runtime_and_install_sibling_can_close_real_group(self):
        self.remote()
        copied_runtime = self.repo / 'project tools/session_lifecycle.py'
        copied_runtime.parent.mkdir()
        shutil.copyfile(SCRIPTS / 'artifact_lifecycle.py', copied_runtime)
        area = self.repo / '.artifacts/session-runs'
        self.python(copied_runtime, 'enroll', '--root', area, '--project', self.repo)
        for name, settings in (
            ('project-runtime', {'runtime': 'project tools/session_lifecycle.py'}),
            ('sibling-runtime', {}),
        ):
            with self.subTest(name=name):
                self.python(copied_runtime, 'register', '--root', area, '--group', name,
                            '--kind', 'work', '--owner', 'fixture', '--reason', 'temporary render')
                put(area, f'{name}/render.txt', 'Temporary')
                self.config['closeout']['runs'] = dict(
                    **settings, root='.artifacts/session-runs', retention_days=30,
                    release=[dict(id=name, owner='fixture', kind='work', released_on='2000-01-01',
                                  reason='Fixture finished')],
                )
                self.write_config()
                plan = self.workspace / f'{name}.json'
                self.assertEqual(self.doc_ops('closeout-plan', '--out', plan)['actions'][0]['id'], name)
                self.doc_ops('closeout-apply', '--plan', plan)
                self.assertFalse((area / name / 'render.txt').exists())
                self.assertEqual(json.loads((area / name / 'run.json').read_bytes())['state'], 'deleted')
                self.assertEqual(self.doc_ops('closeout-plan')['actions'], [])
