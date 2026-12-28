# Contributing

Use a short branch from main. Give pull requests a Conventional Commits title
such as `fix: distinguish stale readings from zero`. Explain the behavior, list the
checks you ran and include a synthetic regression case. Squash merge after review.

## Local checks

In a fresh Python 3.12 virtual environment run

```sh
python -m pip install -r requirements-ci.txt ".[test]"
ruff check .
ruff format --check .
python -m unittest discover -s tests -q
git diff --cached --check
python tools/release_check.py
```

Keep local IDs, IP addresses, keys, screenshots of real installations and logs out
of contributions. Only run hardware tests on an isolated lab with permission.
Use the private channel in SECURITY.md for suspected vulnerabilities.

## Releases

On main, CI checks a wheel and a container before Release Please can open a release
pull request. Review the version and changelog before merging. A merged release
PR creates a GitHub release and publishes a versioned image to
`ghcr.io/lteawoo/smartthings-bridge`. No automatic deployment is configured.
Dependencies retain their own licenses. Contributions are under Apache-2.0.
