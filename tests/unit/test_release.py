import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest

from scripts.package_release import package
from scripts.release_version import eligible_merge, git, next_version, prepare
from scripts.release_changelog import add_unreleased_entries, dependency_entries, release_notes

ROOT = Path(__file__).resolve().parents[2]


def write(repo, name, data):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)


def commit(repo, message):
    subprocess.run(['git', '-C', str(repo), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(repo), 'commit', '-m', message], check=True, capture_output=True)
    return git(repo, 'rev-parse', 'HEAD')


@pytest.fixture
def repo(tmp_path):
    subprocess.run(['git', 'init', '-b', 'main', str(tmp_path)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.name', 'Release test'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.email', 'release-test@example.invalid'], check=True)
    write(tmp_path, 'VERSION', '1.2.0-dev.0\n')
    write(tmp_path, 'frontend/package.json', json.dumps({'name': 'frontend', 'version': '1.2.0-dev.0', 'dependencies': {'react': '19.3.1'}}))
    write(tmp_path, 'frontend/package-lock.json', json.dumps({'name': 'frontend', 'version': '1.2.0-dev.0',
        'lockfileVersion': 3, 'packages': {'': {'name': 'frontend', 'version': '1.2.0-dev.0'}, 'node_modules/react': {'version': '19.3.1'}}}))
    write(tmp_path, 'README.md', 'Repository documentation\n')
    write(tmp_path, 'LICENSE', 'License\n')
    write(tmp_path, 'logo.png', 'tracked-logo-image')
    write(tmp_path, 'CHANGELOG.md', '# Changelog\n\n## Unreleased — 1.2.0\n\n### Added\n\n* New capabilities.\n\n## v1.0\n\n* Old history.\n')
    write(tmp_path, 'docs/usage.md', 'Usage guide\n\n## Use external network interfaces\n\n'
          'Use `ext_intfs` to attach a dedicated physical interface.\n\n'
          '## Development and tests\n\nDeveloper commands\n')
    write(tmp_path, 'docs/tofino.md', 'Tofino setup\n\n## Source builds\n\nSDK build commands\n')
    write(tmp_path, 'docs/compatibility.md', 'Target compatibility\n')
    write(tmp_path, 'examples/networks/README.md', 'Import sample ZIPs through Network archive.\n\n'
          '## Regenerate\n\nDeveloper sample generator\n')
    write(tmp_path, 'runtime/README.md', 'Runtime compatibility notes\n')
    write(tmp_path, 'runtime/p4-language-server/README.md', 'Editor language-server notes\n')
    write(tmp_path, 'backend/main.py', '# application code belongs in images\n')
    write(tmp_path, 'docker/backend/Dockerfile', 'FROM scratch\n')
    write(tmp_path, 'docs/screenshots/preview.png', 'legacy UI preview')
    for screenshot in ('topology', 'tables', 'registers', 'meters', 'mirrors'):
        write(tmp_path, f'docs/screenshots/{screenshot}.png', f'tracked-screenshot-{screenshot}')
    write(tmp_path, 'docker/docker-compose.yaml', 'services: {}\n')
    write(tmp_path, 'docker/p4-files/tutorial/tutorial.p4', '#include "src/headers.p4"\nV1Switch(a(),b(),c(),d(),e(),f()) main;\n')
    write(tmp_path, 'docker/p4-files/tutorial/src/headers.p4', '// included source\n')
    write(tmp_path, 'docker/p4-files/tutorial/tutorial.json', '{"compiled": true}\n')
    write(tmp_path, 'docker/p4-files/tutorial/tutorial.p4info.txt', 'pkg_info {}\n')
    write(tmp_path, 'docker/p4-files/tutorial/tutorial.p4i', 'preprocessor scratch\n')
    write(tmp_path, 'docker/topologies/topology.json', '{"hosts":[],"switches":{},"links":[]}\n')
    write(tmp_path, 'docker/database/p4db.db', 'DO NOT DISTRIBUTE LIVE DATABASE\n')
    write(tmp_path, 'docker/topologies/logs/s1.log', 'DO NOT DISTRIBUTE LOG\n')
    write(tmp_path, 'docker/topologies/pcaps/s1.pcap', 'DO NOT DISTRIBUTE PACKET CAPTURE\n')
    commit(tmp_path, 'Tested PR merge')
    return tmp_path


@pytest.mark.parametrize('current,expected', [('1.2.0-dev.0', '1.2.0'), ('1.2.0-rc.1', '1.2.0'),
    ('1.2.0', '1.2.1'), ('1.2.9', '1.2.10'), ('0.0.0', '0.0.1')])
def test_semantic_release_increment(current, expected):
    assert next_version(current) == expected


@pytest.mark.parametrize('current,expected', [('1.2.0-dev.0', '1.2.0'), ('1.2.3-rc.1', '1.3.0'),
    ('1.2.3', '1.3.0'), ('1.9.9', '1.10.0'), ('0.0.0', '0.1.0')])
def test_minor_release_increment(current, expected):
    assert next_version(current, 'minor') == expected


def test_unknown_release_bump_is_rejected():
    with pytest.raises(ValueError):
        next_version('1.2.3', 'major')


@pytest.mark.parametrize('current', ['1.2', 'v1.2.0', '1.2.0;rm', '01.2.0', 'bad'])
def test_invalid_versions_fail_before_git_changes(current):
    with pytest.raises(ValueError):
        next_version(current)


def test_release_commit_and_frontend_versions_are_synchronized(repo):
    tested = git(repo, 'rev-parse', 'HEAD')
    result = prepare(repo, tested, commit=True)
    assert result['version'] == '1.2.0'
    assert git(repo, 'show', '-s', '--format=%P', result['commit']) == tested
    assert git(repo, 'show', '-s', '--format=%s') == 'Release v1.2.0'
    assert (repo / 'VERSION').read_text() == '1.2.0\n'
    package_json = json.loads((repo / 'frontend/package.json').read_text())
    lock = json.loads((repo / 'frontend/package-lock.json').read_text())
    assert package_json['version'] == lock['version'] == lock['packages']['']['version'] == '1.2.0'
    assert package_json['dependencies']['react'] == lock['packages']['node_modules/react']['version'] == '19.3.1'
    assert 'Co-Authored-By' not in git(repo, 'show', '-s', '--format=%B')
    assert git(repo, 'rev-parse', 'v1.2.0') == result['commit']
    changelog = (repo / 'CHANGELOG.md').read_text()
    assert '## Unreleased' not in changelog
    assert '## 1.2.0 — ' in changelog
    assert release_notes(changelog, '1.2.0') == '### Added\n\n* New capabilities.\n'
    assert 'CHANGELOG.md' in git(repo, 'diff', '--name-only', tested, result['commit']).splitlines()


def test_next_release_promotes_only_new_changelog_entries(repo):
    first = prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    path = repo / 'CHANGELOG.md'
    path.write_text(path.read_text().replace('# Changelog\n', '# Changelog\n\n## Unreleased\n\n* New patch fix.\n', 1))
    tested = commit(repo, 'Next merged pull request')
    second = prepare(repo, tested, commit=True)
    assert first['version'] == '1.2.0'
    assert second['version'] == '1.2.1'
    assert 'Unreleased' not in path.read_text()
    assert release_notes(path.read_text(), '1.2.1') == '* New patch fix.\n'
    assert release_notes(path.read_text(), '1.2.0') == '### Added\n\n* New capabilities.\n'


def test_invalid_changelog_fails_without_changing_release_files(repo):
    write(repo, 'CHANGELOG.md', '# Changelog\n\n## Unreleased\n\none\n\n## Unreleased\n\ntwo\n')
    tested = commit(repo, 'Ambiguous changelog')
    with pytest.raises(ValueError, match='ambiguous'):
        prepare(repo, tested, commit=True)
    assert git(repo, 'rev-parse', 'HEAD') == tested
    assert git(repo, 'status', '--porcelain', '--untracked-files=no') == ''


def test_retry_reuses_reserved_version_even_after_main_advances(repo):
    tested = git(repo, 'rev-parse', 'HEAD')
    first = prepare(repo, tested, commit=True)
    assert prepare(repo, tested, commit=True)['commit'] == first['commit']
    write(repo, 'next-merge.txt', 'later PR\n')
    commit(repo, 'Another merged pull request')
    retried = prepare(repo, tested, commit=True)
    assert retried['reused'] == 'true'
    assert retried['reserve_needed'] == 'false'
    assert git(repo, 'rev-parse', 'HEAD') == first['commit']
    assert (repo / 'VERSION').read_text().strip() == '1.2.0'


def test_stale_unreserved_tested_source_is_skipped(repo):
    tested = git(repo, 'rev-parse', 'HEAD')
    write(repo, 'new-merge.txt', 'newer commit\n')
    newer = commit(repo, 'Newer merge')
    result = prepare(repo, tested, commit=True)
    assert result['ready'] == 'false'
    assert git(repo, 'rev-parse', 'HEAD') == newer
    assert (repo / 'VERSION').read_text().strip() == '1.2.0-dev.0'


def test_tag_collision_is_an_error(repo):
    tested = git(repo, 'rev-parse', 'HEAD')
    subprocess.run(['git', '-C', str(repo), 'tag', 'v1.2.0'], check=True)
    with pytest.raises(ValueError, match='does not reserve'):
        prepare(repo, tested, commit=True)


def test_commit_association_accepts_squash_and_excludes_direct_pushes():
    sha = 'a' * 40
    merged = {'merged_at': '2026-10-31T12:00:00Z', 'merge_commit_sha': sha,
              'base': {'ref': 'main', 'repo': {'full_name': 'owner/repo'}}}
    assert eligible_merge([[merged]], 'owner/repo', sha)
    assert not eligible_merge([], 'owner/repo', sha)
    assert not eligible_merge([dict(merged, merged_at=None)], 'owner/repo', sha)
    assert not eligible_merge([merged], 'owner/repo', 'b' * 40)
    assert not eligible_merge([merged], 'fork/repo', sha)


def test_real_cli_releases_nightly_promotion_as_patch_with_dependency_notes(repo, tmp_path):
    first = prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    write(repo, 'frontend/package.json', (repo / 'frontend/package.json').read_text().replace('19.3.1', '19.4.0'))
    tested = commit(repo, 'Bump react from 19.3.1 to 19.4.0 in /frontend (#7)')
    metadata, output = tmp_path / 'prs.json', tmp_path / 'output.txt'
    metadata.write_text(json.dumps([[{'merged_at': '2026-12-01T00:00:00Z', 'merge_commit_sha': tested,
        'base': {'ref': 'main', 'repo': {'full_name': 'owner/repo'}},
        'head': {'ref': 'nightly', 'repo': {'full_name': 'owner/repo'}}}]]))
    dependency_prs, promoted = tmp_path / 'dependency-prs.json', tmp_path / 'promoted.txt'
    dependency_prs.write_text(json.dumps([
        {'number': 7, 'title': 'Bump react from 19.3.1 to 19.4.0 in /frontend', 'mergeCommit': {'oid': tested}},
        {'number': 3, 'title': 'Bump flask from 3.1.2 to 3.1.3 in /backend', 'mergeCommit': {'oid': 'c' * 40}}]))
    promoted.write_text(tested + '\n')
    subprocess.run([sys.executable, str(ROOT / 'scripts/release_version.py'), '--repo', str(repo),
                    '--tested-sha', tested, '--merged-prs', str(metadata), '--repository', 'owner/repo',
                    '--dependency-prs', str(dependency_prs), '--promoted-commits', str(promoted),
                    '--commit', '--output', str(output)], check=True, capture_output=True)
    assert first['version'] == '1.2.0'
    assert 'version=1.2.1' in output.read_text() and 'bump=patch' in output.read_text()
    assert git(repo, 'rev-parse', 'v1.2.1') == git(repo, 'rev-parse', 'HEAD')
    assert release_notes((repo / 'CHANGELOG.md').read_text(), '1.2.1') == \
        '### Dependencies\n\n* Bump react from 19.3.1 to 19.4.0 in /frontend (#7)\n'


def test_dependency_entries_follow_promoted_merge_commits():
    prs = [{'number': 9, 'title': 'Bump b ', 'mergeCommit': {'oid': 'b' * 40}},
           {'number': 4, 'title': 'Bump a', 'mergeCommit': {'oid': 'a' * 40}},
           {'number': 5, 'title': 'Bump c', 'mergeCommit': None}]
    assert dependency_entries(prs, ['a' * 40, 'b' * 40]) == ['* Bump a (#4)', '* Bump b (#9)']
    assert dependency_entries(prs, []) == []


def test_dependency_entries_join_the_pending_release_once():
    released = '# Changelog\n\n## 1.0.0 — 2026-01-01\n\n* Old.\n'
    first = add_unreleased_entries(released, 'Dependencies', ['* Bump a (#1)', '* Bump a (#1)', ''])
    assert first == '# Changelog\n\n## Unreleased\n\n### Dependencies\n\n* Bump a (#1)\n\n## 1.0.0 — 2026-01-01\n\n* Old.\n'
    second = add_unreleased_entries(first, 'Dependencies', ['* Bump a (#1)', '* Bump b (#2)'])
    assert release_notes(second.replace('## Unreleased', '## 1.1.0'), '1.1.0') == \
        '### Dependencies\n\n* Bump a (#1)\n* Bump b (#2)\n'
    assert add_unreleased_entries(second, 'Dependencies', ['* Bump b (#2)']) == second
    pending = '# Changelog\n\n## Unreleased\n\n### Fixed\n\n* Bug.\n\n## 1.0.0\n\n* Old.\n'
    assert release_notes(add_unreleased_entries(pending, 'Dependencies', ['* Bump c (#3)']).replace(
        '## Unreleased', '## 1.1.0'), '1.1.0') == '### Fixed\n\n* Bug.\n\n### Dependencies\n\n* Bump c (#3)\n'


def test_real_cli_does_not_release_unassociated_direct_push(repo, tmp_path):
    metadata, output = tmp_path / 'prs.json', tmp_path / 'output.txt'
    metadata.write_text('[]')
    tested = git(repo, 'rev-parse', 'HEAD')
    subprocess.run([sys.executable, str(ROOT / 'scripts/release_version.py'), '--repo', str(repo),
                    '--tested-sha', tested, '--merged-prs', str(metadata), '--repository', 'owner/repo',
                    '--commit', '--output', str(output)], check=True, capture_output=True)
    assert 'ready=false' in output.read_text()
    assert git(repo, 'rev-parse', 'HEAD') == tested


def test_archive_matches_deployment_layout_and_excludes_private_state(repo, tmp_path):
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    write(repo, 'docker/p4-files/private.p4', 'UNTRACKED SECRET\n')
    write(repo, 'docker/topologies/local.json', 'UNTRACKED TOPOLOGY\n')
    write(repo, 'docs/screenshots/private.png', 'UNTRACKED PRIVATE SCREENSHOT\n')
    # Modified tracked working files must not leak into the tagged release.
    write(repo, 'docker/p4-files/tutorial/src/headers.p4', 'UNCOMMITTED SECRET\n')
    output = tmp_path / 'download' / 'UniCorn-P4.tar.gz'
    package(repo, output)
    with tarfile.open(output) as archive:
        names = archive.getnames()
        assert 'UniCorn-P4/docker-compose.yaml' in names
        assert 'UniCorn-P4/docker-compose.tofino.yaml' in names
        assert 'UniCorn-P4/p4-files/tutorial/tutorial.p4' in names
        assert 'UniCorn-P4/p4-files/tutorial/tutorial.json' in names
        assert 'UniCorn-P4/p4-files/tutorial/tutorial.p4info.txt' in names
        assert 'UniCorn-P4/topologies/topology.json' in names
        assert 'UniCorn-P4/database/.empty' in names
        assert 'UniCorn-P4/CHANGELOG.md' in names
        assert 'UniCorn-P4/docs/usage.md' in names
        assert {member.name.removeprefix('UniCorn-P4/') for member in archive if member.isfile()} == {
            'VERSION', 'LICENSE', 'CHANGELOG.md', 'README.md',
            'docker-compose.yaml', 'docker-compose.tofino.yaml', 'database/.empty',
            'p4-files/tutorial/tutorial.p4', 'p4-files/tutorial/tutorial.json',
            'p4-files/tutorial/tutorial.p4info.txt', 'p4-files/tutorial/src/headers.p4',
            'topologies/topology.json', 'examples/networks/README.md',
            'docs/usage.md', 'docs/tofino.md', 'docs/compatibility.md',
        }
        assert archive.extractfile('UniCorn-P4/VERSION').read() == b'1.2.0\n'
        assert archive.extractfile('UniCorn-P4/p4-files/tutorial/src/headers.p4').read() == b'// included source\n'
        deployment = archive.extractfile('UniCorn-P4/docker-compose.yaml').read().decode()
        assert deployment.count(':latest') == 3
        for component in ('backend', 'netsim', 'frontend'):
            assert f'image: unituekn/unicornp4-{component}:latest' in deployment
        assert 'build:' not in deployment
        assert 'context:' not in deployment
        assert ':1.2.0' not in deployment
        native = archive.extractfile('UniCorn-P4/docker-compose.tofino.yaml').read().decode()
        assert 'unicornp4-frontend' not in native
        assert 'image: unituekn/unicornp4-backend:tofino-latest' in native
        assert 'image: unituekn/unicornp4-netsim:tofino-latest' in native
        assert 'image: unituekn/unicornp4-tofino-sdk:compiler-latest' in native
        assert native.count('-latest') == 3
        assert 'build:' not in native and 'context:' not in native and '../' not in native
        assert 'TOFINO_COMPILER_URL: http://127.0.0.1:8080' in native
        assert '--host, 127.0.0.1' in native
        assert 'read_only: true' in native
        readme = archive.extractfile('UniCorn-P4/README.md').read().decode()
        assert 'The Compose file uses published `latest` images.' in readme
        assert 'docker compose pull\ndocker compose up -d' in readme
        assert 'docker compose -f docker-compose.yaml -f docker-compose.tofino.yaml up -d' in readme
        assert 'Repository documentation' not in readme
        assert 'Developer commands' not in archive.extractfile('UniCorn-P4/docs/usage.md').read().decode()
        assert b'ext_intfs' in archive.extractfile('UniCorn-P4/docs/usage.md').read()
        assert b'SDK build commands' not in archive.extractfile('UniCorn-P4/docs/tofino.md').read()
        assert b'Developer sample generator' not in archive.extractfile('UniCorn-P4/examples/networks/README.md').read()
        assert 'pinned to this release' not in readme
        assert not any(name.endswith(('.db', '.log', '.pcap', '.p4i')) for name in names)
        assert not any('private' in name or 'local.json' in name for name in names)
        assert all(name.startswith('UniCorn-P4') for name in names)


@pytest.mark.parametrize('tofino', [False, True])
def test_extracted_bundle_has_all_compose_mounts_without_source_checkout(repo, tmp_path, tofino):
    if not shutil.which('docker'):
        pytest.skip('Compose configuration check requires the Docker CLI')
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    output = tmp_path / 'release.tar.gz'
    package(repo, output)
    extracted = tmp_path / 'download with spaces'
    with tarfile.open(output) as archive:
        archive.extractall(extracted, filter='data')
    root = extracted / 'UniCorn-P4'
    command = ['docker', 'compose', '--env-file', '/dev/null', '-f', 'docker-compose.yaml']
    if tofino:
        command += ['-f', 'docker-compose.tofino.yaml']
    result = subprocess.run(command + ['config', '--format', 'json'], cwd=root,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)['services']
    expected_images = {
        'unituekn/unicornp4-backend:latest',
        'unituekn/unicornp4-netsim:latest',
        'unituekn/unicornp4-frontend:latest',
    }
    if tofino:
        expected_images = {
            'unituekn/unicornp4-backend:tofino-latest',
            'unituekn/unicornp4-netsim:tofino-latest',
            'unituekn/unicornp4-frontend:latest',
            'unituekn/unicornp4-tofino-sdk:compiler-latest',
        }
    assert {service['image'] for service in services.values()} == expected_images
    for service in services.values():
        assert 'build' not in service
        for mount in service.get('volumes', []):
            assert mount['type'] == 'bind'
            source = Path(mount['source'])
            assert source.is_relative_to(root)
            assert source.is_dir()


def test_archive_is_reproducible(repo, tmp_path):
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    first, second = tmp_path / 'one.tar.gz', tmp_path / 'two.tar.gz'
    package(repo, first)
    package(repo, second)
    assert hashlib.sha256(first.read_bytes()).digest() == hashlib.sha256(second.read_bytes()).digest()


def test_public_network_samples_are_packaged_without_untracked_archives(repo, tmp_path):
    write(repo, 'examples/networks/README.md', '[Public source](../p4/runtime-lab/include.p4)\n\n'
          '## Regenerate\n\nRun scripts/create-sample-networks.py\n')
    write(repo, 'examples/networks/two-host-forwarding.zip', 'tracked sample archive')
    write(repo, 'examples/networks/campus-telemetry.zip', 'tracked public campus archive')
    write(repo, 'examples/p4/runtime-lab/include.p4', '// public sample fragment\n')
    commit(repo, 'Add public network samples')
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    write(repo, 'examples/networks/private.zip', 'UNTRACKED PRIVATE NETWORK')
    output = tmp_path / 'samples.tar.gz'
    package(repo, output)
    with tarfile.open(output) as archive:
        names = archive.getnames()
        assert 'UniCorn-P4/examples/networks/README.md' in names
        assert 'UniCorn-P4/examples/networks/two-host-forwarding.zip' in names
        assert 'UniCorn-P4/examples/networks/campus-telemetry.zip' in names
        assert archive.extractfile('UniCorn-P4/examples/networks/campus-telemetry.zip').read() == b'tracked public campus archive'
        assert 'UniCorn-P4/p4-files/runtime-lab/include.p4' in names
        assert b'(../../p4-files/runtime-lab/include.p4)' in archive.extractfile('UniCorn-P4/examples/networks/README.md').read()
        assert b'create-sample-networks.py' not in archive.extractfile('UniCorn-P4/examples/networks/README.md').read()
        assert not any('private.zip' in name for name in names)


def test_resource_sample_requires_compiled_outputs_and_maps_to_archive(repo, tmp_path):
    write(repo, 'tests/fixtures/resources.p4', 'V1Switch(a(),b(),c(),d(),e(),f()) main;\n')
    write(repo, 'tests/fixtures/topology.json', '{"hosts":[],"switches":{},"links":[]}\n')
    commit(repo, 'Resource sample')
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    with pytest.raises(ValueError, match='resources.json'):
        package(repo, tmp_path / 'missing.tar.gz')
    compiled = tmp_path / 'compiled'
    for sample in ('tutorial/tutorial', 'resources/resources'):
        write(compiled, f'p4-files/{sample}.json', '{}')
        write(compiled, f'p4-files/{sample}.p4info.txt', 'pkg_info {}')
    output = tmp_path / 'complete.tar.gz'
    package(repo, output, compiled_dir=compiled)
    with tarfile.open(output) as archive:
        assert 'UniCorn-P4/p4-files/resources/resources.json' in archive.getnames()
        assert 'UniCorn-P4/p4-files/resources/resources.p4info.txt' in archive.getnames()
        assert 'UniCorn-P4/topologies/resources.json' in archive.getnames()


def test_optional_tofino_sources_and_documentation_are_packaged_without_bmv2_compilation(repo, tmp_path):
    write(repo, 'examples/p4/tofino/resources.p4', '#include <tna.p4>\nPipeline() pipe; Switch(pipe) main;\n')
    write(repo, 'docs/tofino.md', 'Optional source checkout setup\n')
    write(repo, 'docker/tofino/README.md', 'Pinned native model details\n')
    write(repo, 'tests/tofino/README.md', 'Native validation\n')
    commit(repo, 'Add optional native sources')
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    output = tmp_path / 'tofino.tar.gz'
    package(repo, output)
    with tarfile.open(output) as archive:
        names = archive.getnames()
        assert 'UniCorn-P4/p4-files/tofino/resources.p4' in names
        assert 'UniCorn-P4/p4-files/tofino/resources.json' not in names
        assert 'UniCorn-P4/docs/tofino.md' in names
        assert 'UniCorn-P4/docker/tofino/README.md' not in names
        assert 'UniCorn-P4/tests/tofino/README.md' not in names


def test_nightly_changelog_records_grouped_versions_once(tmp_path):
    changelog = tmp_path / 'CHANGELOG.md'
    changelog.write_text('# Changelog\n\n## 1.0.0\n')
    prs = tmp_path / 'prs.json'
    prs.write_text(json.dumps([{'number': 42, 'title': 'Bump the frontend group',
        'body': 'Updates `@testing-library/user-event` from 14.6.14 to 14.6.15\r\n'
                '<details>Release notes</details>\nUpdates `vite` from 8.4.1 to 8.4.2',
        'mergeCommit': {'oid': 'a' * 40}}]))
    promoted = tmp_path / 'promoted.txt'
    promoted.write_text('a' * 40 + '\n')
    for _ in range(2):
        subprocess.run([sys.executable, str(ROOT / 'scripts/release_changelog.py'),
                        '--changelog', str(changelog), '--dependency-prs', str(prs),
                        '--promoted-commits', str(promoted)], check=True)
    assert changelog.read_text() == (
        '# Changelog\n\n## Unreleased\n\n### Dependencies\n\n'
        '* Bump `@testing-library/user-event` from 14.6.14 to 14.6.15 (#42)\n'
        '* Bump `vite` from 8.4.1 to 8.4.2 (#42)\n\n## 1.0.0\n')


def test_dependabot_security_update_merged_directly_into_main(repo, tmp_path):
    tested = git(repo, 'rev-parse', 'HEAD')
    metadata = tmp_path / 'prs.json'
    metadata.write_text(json.dumps([[{
        'merged_at': '2026-12-01T00:00:00Z', 'merge_commit_sha': tested,
        'base': {'ref': 'main', 'repo': {'full_name': 'owner/repo'}},
        'user': {'login': 'dependabot[bot]'}, 'title': 'Bump ws from 8.21.3 to 8.23.2',
        'number': 43,
    }]]))
    subprocess.run([sys.executable, str(ROOT / 'scripts/release_version.py'), '--repo', str(repo),
                    '--tested-sha', tested, '--merged-prs', str(metadata), '--repository', 'owner/repo',
                    '--commit'], check=True, capture_output=True)
    notes = release_notes((repo / 'CHANGELOG.md').read_text(), '1.2.0')
    assert '* New capabilities.' in notes
    assert '* Bump ws from 8.21.3 to 8.23.2 (#43)' in notes


def test_queued_merges_publish_distinct_tested_trees_and_keep_newer_main(repo, tmp_path_factory):
    from scripts.reserve_release import reserve

    first = git(repo, 'rev-parse', 'HEAD')
    path = repo / 'CHANGELOG.md'
    path.write_text(path.read_text().replace('* New capabilities.', '* New capabilities.\n* Second change.'))
    write(repo, 'second.txt', 'second')
    second = commit(repo, 'Second merge')
    package = repo / 'frontend/package.json'
    package.write_text(package.read_text().replace('19.3.1', '19.4.0'))
    third = commit(repo, 'Third merge')
    remote = tmp_path_factory.mktemp('origin')
    git(repo, 'init', '--bare', str(remote))
    git(repo, 'remote', 'add', 'origin', str(remote))
    git(repo, 'push', 'origin', 'main')

    for index, tested in enumerate([first, second, third]):
        git(repo, 'switch', '--detach', tested)
        result = prepare(repo, tested, commit=True, queued=True, fallback=f'* Merge {index} (#{index + 1})')
        tag = f'v1.2.{index}'
        assert result['tag'] == tag
        reserve(repo, result['commit'], tag)
        assert git(repo, 'rev-parse', 'HEAD') == result['commit']
        assert git(repo, 'rev-parse', f'{tag}^') == tested
        assert git(repo, 'merge-base', tag, 'origin/main') == result['commit']
        assert git(repo, 'show', 'origin/main:VERSION') == tag[1:]
        assert '19.4.0' in git(repo, 'show', 'origin/main:frontend/package.json')
        assert ('19.4.0' in package.read_text()) == (index == 2)
        assert (repo / 'second.txt').exists() == (index > 0)
        if index == 0:
            assert 'Second change' not in path.read_text()
            assert '## Unreleased' in git(repo, 'show', 'origin/main:CHANGELOG.md')

    text = git(repo, 'show', 'origin/main:CHANGELOG.md')
    assert release_notes(text, '1.2.0') == '### Added\n\n* New capabilities.\n'
    assert release_notes(text, '1.2.1') == '### Added\n\n* Second change.\n'
    assert release_notes(text, '1.2.2') == '### Changed\n\n* Merge 2 (#3)\n'
    assert 'Unreleased' not in text
    git(repo, 'switch', '--detach', second)
    retry = prepare(repo, second, commit=True, queued=True)
    assert retry['tag'] == 'v1.2.1' and retry['reserve_needed'] == 'false'


def test_main_pr_title_fills_empty_release_notes(repo, tmp_path):
    prepare(repo, git(repo, 'rev-parse', 'HEAD'), commit=True)
    write(repo, 'fix.txt', 'fix')
    tested = commit(repo, 'Fix')
    metadata = tmp_path / 'prs.json'
    metadata.write_text(json.dumps([[{
        'merged_at': '2026-12-01T00:00:00Z', 'merge_commit_sha': tested,
        'base': {'ref': 'main', 'repo': {'full_name': 'owner/repo'}},
        'title': 'Fix the log viewer', 'number': 44,
    }]]))
    subprocess.run([sys.executable, str(ROOT / 'scripts/release_version.py'), '--repo', str(repo),
                    '--tested-sha', tested, '--merged-prs', str(metadata), '--repository', 'owner/repo',
                    '--queued', '--commit'], check=True, capture_output=True)
    notes = release_notes((repo / 'CHANGELOG.md').read_text(), '1.2.1')
    assert notes == '### Changed\n\n* Fix the log viewer (#44)\n'


def test_release_retries_if_main_moves_during_atomic_push(repo, tmp_path_factory, monkeypatch):
    from scripts.reserve_release import reserve

    tested = git(repo, 'rev-parse', 'HEAD')
    remote = tmp_path_factory.mktemp('origin')
    git(repo, 'init', '--bare', str(remote))
    git(repo, 'remote', 'add', 'origin', str(remote))
    git(repo, 'push', 'origin', 'main')
    write(repo, 'later.txt', 'from a concurrent merge')
    later = commit(repo, 'Merge while reserving')
    git(repo, 'switch', '--detach', tested)
    result = prepare(repo, tested, commit=True, queued=True)
    run = subprocess.run
    attempts = []

    def advance_main(args, **kwargs):
        if 'push' in args and '--atomic' in args:
            attempts.append(args)
            if len(attempts) == 1:
                git(repo, 'push', 'origin', f'{later}:refs/heads/main')
        return run(args, **kwargs)

    monkeypatch.setattr(subprocess, 'run', advance_main)
    reserve(repo, result['commit'], result['tag'])
    assert len(attempts) == 2
    assert git(repo, 'show', 'origin/main:later.txt') == 'from a concurrent merge'
    assert git(repo, 'rev-parse', 'HEAD') == result['commit']
    assert not (repo / 'later.txt').exists()
    assert git(remote, 'rev-parse', result['tag']) == result['commit']
