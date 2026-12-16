"""Atomically publish a tested tag and carry only its release metadata onto main."""
from pathlib import Path
import subprocess
import sys

if __package__:
    from .release_changelog import carry_releases
    from .release_version import RELEASE_FILES, git, next_version, write_metadata
else:
    from release_changelog import carry_releases
    from release_version import RELEASE_FILES, git, next_version, write_metadata


def reserve(repo, commit, tag):
    source = git(repo, 'rev-parse', f'{commit}^')
    version = git(repo, 'show', f'{commit}:VERSION')
    if tag != f'v{version}' or git(repo, 'rev-parse', tag) != commit or git(repo, 'rev-parse', 'HEAD') != commit:
        raise ValueError('Expected the checked-out release commit and matching tag')
    if git(repo, 'status', '--porcelain', '--untracked-files=no'):
        raise ValueError('Release reservation requires a clean tracked worktree')
    published = (repo / 'CHANGELOG.md').read_text()
    for _ in range(5):
        git(repo, 'fetch', 'origin', 'main')
        main = git(repo, 'rev-parse', 'origin/main')
        if git(repo, 'merge-base', source, main) != source:
            raise ValueError('Tested source is no longer on main')
        target = commit
        if main != source:
            # Preserve main's newer code and manifests. The second parent keeps
            # the exact tested tag reachable for the Tofino publication check.
            git(repo, 'switch', '--detach', main)
            current = (repo / 'VERSION').read_text().strip()
            if next_version(current) != version:
                raise ValueError('Unexpected version on main')
            notes = carry_releases((repo / 'CHANGELOG.md').read_text(), published)
            write_metadata(repo, version, notes)
            git(repo, 'add', *sorted(RELEASE_FILES))
            target = git(repo, '-c', 'user.name=github-actions[bot]',
                         '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                         'commit-tree', git(repo, 'write-tree'), '-p', main, '-p', commit,
                         '-m', f'Merge release {tag} into main')
            git(repo, 'restore', '--source=HEAD', '--staged', '--worktree', *sorted(RELEASE_FILES))
            git(repo, 'switch', '--detach', commit)
        pushed = subprocess.run(['git', '-C', str(repo), 'push', '--atomic', 'origin',
                                 f'{target}:refs/heads/main', f'refs/tags/{tag}'])
        if pushed.returncode == 0:
            return
        git(repo, 'fetch', 'origin', 'main')
        if git(repo, 'rev-parse', 'origin/main') == main:
            pushed.check_returncode()
    raise RuntimeError('main advanced on every release push attempt')


if __name__ == '__main__':
    reserve(Path.cwd(), *sys.argv[1:])
