"""Prepare an idempotent release commit from a successfully tested merge.

This performs local Git changes only. The release workflow separately reserves
the commit/tag with an atomic push after validating merged-PR provenance.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .release_changelog import (add_unreleased_entries, carry_releases, dependency_bullets,
                                    dependency_entries, promote_changelog, release_notes)
else:
    from release_changelog import (add_unreleased_entries, carry_releases, dependency_bullets,
                                    dependency_entries, promote_changelog, release_notes)

VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?")
RELEASE_FILES = {"VERSION", "frontend/package.json", "frontend/package-lock.json", "CHANGELOG.md"}


def next_version(current, bump="patch"):
    match = VERSION_PATTERN.fullmatch(current.strip())
    if match is None:
        raise ValueError("VERSION must contain a three-component semantic version")
    major, minor, patch, prerelease = match.groups()
    if bump == "minor":
        # A prerelease of x.y.0 already announces that minor release.
        return f"{major}.{minor if prerelease and patch == '0' else int(minor) + 1}.0"
    if bump != "patch":
        raise ValueError("Release bump must be 'patch' or 'minor'")
    return f"{major}.{minor}.{int(patch) if prerelease else int(patch) + 1}"


def _merged_into_main(pages, repository, sha):
    """GitHub commit->PR association supports merge, squash and rebase merges."""
    requests = [item for page in pages for item in page] if pages and isinstance(pages[0], list) else pages
    return [pr for pr in requests
            if pr.get("merged_at") and pr.get("merge_commit_sha") == sha
            and pr.get("base", {}).get("ref") == "main"
            and pr.get("base", {}).get("repo", {}).get("full_name") == repository]


def eligible_merge(pages, repository, sha):
    return bool(_merged_into_main(pages, repository, sha))


def git(repo, *arguments):
    return subprocess.check_output(["git", "-C", str(repo), *arguments], text=True).strip()


def write_metadata(repo, version, promoted):
    changelog = repo / "CHANGELOG.md"
    (repo / "VERSION").write_text(version + "\n")
    changelog.write_text(promoted)
    for filename in ("frontend/package.json", "frontend/package-lock.json"):
        path = repo / filename
        data = json.loads(path.read_text())
        data["version"] = version
        if filename.endswith("package-lock.json"):
            data.setdefault("packages", {}).setdefault("", {})["version"] = version
        path.write_text(json.dumps(data, indent=2) + "\n")


def prepare(repo, tested_sha, commit=False, bump="patch", dependency_updates=(), fallback=None, queued=False):
    if not re.fullmatch(r"[0-9a-f]{40}", tested_sha):
        raise ValueError("Expected the full tested commit SHA")
    head = git(repo, "rev-parse", "HEAD")
    if git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Release preparation requires a clean tracked worktree")
    source_version = git(repo, "show", f"{tested_sha}:VERSION")
    version = next_version(source_version, bump)
    previous = None
    while True:
        tag = f"v{version}"
        existing = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
                                  capture_output=True, text=True)
        if existing.returncode:
            break
        reserved = existing.stdout.strip()
        source = git(repo, "show", "-s", "--format=%P", reserved)
        message = git(repo, "show", "-s", "--format=%B", reserved)
        if (not re.fullmatch(r"[0-9a-f]{40}", source)
                or message.splitlines()[0] != f"Release v{version}"
                or f"Release-Source: {source}" not in message.splitlines()
                or not set(git(repo, "diff", "--name-only", source, reserved).splitlines()).issubset(RELEASE_FILES)
                or git(repo, "show", f"{reserved}:VERSION") != version):
            raise ValueError(f"Existing {tag} does not reserve this tested source")
        if source != tested_sha:
            # Several merges can share the same VERSION until the first job
            # publishes. Only advance past verified releases of earlier sources.
            if not queued or git(repo, "merge-base", source, tested_sha) != source:
                raise ValueError(f"Existing {tag} does not reserve this tested source")
            previous = reserved
            version = next_version(version)
            continue
        if commit and head != reserved:
            subprocess.run(["git", "-C", str(repo), "checkout", "--detach", reserved], check=True)
        return {"ready": "true", "version": version, "tag": tag, "commit": reserved,
                "reused": "true", "reserve_needed": "false"}
    if head != tested_sha:
        parents = git(repo, "show", "-s", "--format=%P", head).split()
        message = git(repo, "show", "-s", "--format=%B", head)
        changed = set(git(repo, "diff", "--name-only", tested_sha, head).splitlines())
        if (parents != [tested_sha] or message.splitlines()[0] != f"Release v{version}"
                or f"Release-Source: {tested_sha}" not in message.splitlines()
                or not changed.issubset(RELEASE_FILES)
                or git(repo, "show", "HEAD:VERSION") != version):
            return {"ready": "false", "reason": "main has advanced beyond the tested merge"}
        # A previous attempt reserved this exact release; finish publishing it.
        result = {"ready": "true", "version": version, "tag": tag, "commit": head, "reused": "true", "reserve_needed": "true"}
    else:
        if git(repo, "status", "--porcelain", "--untracked-files=no"):
            raise ValueError("Release preparation requires a clean tracked worktree")
        changelog = repo / 'CHANGELOG.md'
        text = changelog.read_text()
        if previous:
            text = carry_releases(text, git(repo, "show", f"{previous}:CHANGELOG.md"))
        pending = add_unreleased_entries(text, "Dependencies", dependency_updates)
        promoted = promote_changelog(pending, version)
        if fallback and not release_notes(promoted, version):
            promoted = promote_changelog(add_unreleased_entries(pending, "Changed", [fallback]), version)
        write_metadata(repo, version, promoted)
        if not commit:
            return {"ready": "true", "version": version, "tag": tag, "commit": "", "reused": "false"}
        subprocess.run(["git", "-C", str(repo), "add", *sorted(RELEASE_FILES)], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=github-actions[bot]",
                        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                        "commit", "-m", f"Release v{version}", "-m", f"Release-Source: {tested_sha}"], check=True)
        result = {"ready": "true", "version": version, "tag": tag,
                  "commit": git(repo, "rev-parse", "HEAD"), "reused": "false", "reserve_needed": "true"}
    existing = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
                              capture_output=True, text=True)
    if existing.returncode == 0:
        if existing.stdout.strip() != result["commit"]:
            raise ValueError(f"Existing {tag} points to a different commit")
    elif commit:
        subprocess.run(["git", "-C", str(repo), "tag", tag, result["commit"]], check=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--tested-sha", required=True)
    parser.add_argument("--merged-prs", type=Path)
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--dependency-prs", type=Path,
                        help="gh pr list JSON (number,title,mergeCommit) of Dependabot PRs merged into nightly")
    parser.add_argument("--promoted-commits", type=Path,
                        help="commit SHAs of the merged nightly pull request, one per line")
    parser.add_argument("--queued", action="store_true")
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    pages = json.loads(args.merged_prs.read_text()) if args.merged_prs else None
    if pages is not None and not eligible_merge(pages, args.repository, args.tested_sha):
        result = {"ready": "false", "reason": "tested commit is not an associated merged PR on main"}
    else:
        updates = []
        if args.dependency_prs and args.promoted_commits:
            updates = dependency_entries(json.loads(args.dependency_prs.read_text()),
                                         args.promoted_commits.read_text().split())
        fallback = None
        for pr in _merged_into_main(pages or [], args.repository, args.tested_sha):
            if pr.get("title") and pr.get("number"):
                fallback = f"* {pr['title'].strip()} (#{pr['number']})"
            if (pr.get("user") or {}).get("login") == "dependabot[bot]":
                updates.extend(dependency_bullets(pr))
        result = prepare(args.repo, args.tested_sha, args.commit, dependency_updates=updates,
                         fallback=fallback, queued=args.queued)
        result["bump"] = "patch"
    if args.output:
        with args.output.open("a") as destination:
            destination.write("".join(f"{key}={value}\n" for key, value in result.items()))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
