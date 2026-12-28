"""Inspect staged bytes without printing file contents."""

import hashlib
import re
import subprocess
from pathlib import PurePosixPath


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    problems = []
    patterns = [
        rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
        rb"(?i)\b(?:gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{16,}",
        rb"(?i)https?://[^/\s]+:[^/\s]+@",
        rb"(?i)\b(?:[A-F0-9]{2}:){5}[A-F0-9]{2}\b",
        rb"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b",
        rb"(?i)(?:/home/|[a-z]:[\\/]users[\\/])[\w.-]+",
        rb'(?i)"(?:password|access_token|api_key|webhook)"\s*:\s*"[^"]+"',
    ]
    files = git("ls-files", "-z").decode().rstrip("\0").split("\0")
    if files == [""]:
        raise SystemExit("No tracked files to check")
    # Reviewed screenshots from the offline dashboard fixture only.
    previews = {
        "docs/en/dashboard.png": "2ced85b840ed6e553c4eee702994b34ee4cc1f351efcdffb4352d571a3d918c3",
        "docs/ko/dashboard.png": "d98161d5aa531c865334a9ba72c70e2f7e74f372194ea26cecb16c2e16c88b3b",
    }
    for name in files:
        if name in previews:
            if hashlib.sha256(git("show", ":" + name)).hexdigest() != previews[name]:
                problems.append(name)
            continue
        p = PurePosixPath(name)
        if name not in {
            ".gitignore",
            ".dockerignore",
            "Dockerfile",
            "compose.yaml",
            "pyproject.toml",
            "examples/demo.json",
            "README.md",
            "RELEASE.md",
            "deploy/capbridge-source.service",
            "deploy/capbridge-source.timer",
            "SECURITY.md",
            "README.ko.md",
            "AGENTS.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "CODE_OF_CONDUCT.md",
            "LICENSE",
            "MANIFEST.in",
            "NOTICE",
            ".editorconfig",
            ".gitattributes",
            ".release-please-manifest.json",
            "release-please-config.json",
            "requirements-ci.txt",
        } and not (
            (
                p.parts[0] in {"tests", "tools", "capbridge", "integration"}
                and p.suffix in {".py", ".lua"}
            )
            or (p.parts[0] == ".github" and p.suffix in {".yml", ".yaml", ".md"})
            or (p.parts[0] == "docs" and p.suffix == ".md")
            or (
                p.parent == PurePosixPath("frontend")
                and (
                    p.name
                    in {
                        "package.json",
                        "tsconfig.json",
                        "pnpm-lock.yaml",
                        "SHADCN-LICENSE.md",
                        "index.html",
                    }
                    or p.suffix in {".css", ".ts", ".tsx"}
                )
            )
        ):
            problems.append(name)
            continue
        data = git("show", ":" + name)
        if b"\x00" in data or any(re.search(expr, data) for expr in patterns):
            problems.append(name)
    if problems:
        raise SystemExit("Inspect staged files: " + ", ".join(problems))
    print("Checked staged files:", len(files))


if __name__ == "__main__":
    main()
