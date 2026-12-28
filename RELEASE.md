# Candidate checklist

The source is licensed under [Apache-2.0](LICENSE). Before tagging a release,
review contributor rights, package name availability and dependency notices.
Check the Python environment and final container image for vulnerabilities.
Verify that a private reporting channel is available. Never upload a generated
Edge package, local certificate, device inventory or private configuration.

1. Use a clean checkout. Install the test extra and Ruff. Run
   `ruff check .`, `ruff format --check .`, `python -m unittest discover -s tests -q`.
2. Review staged files manually and run `python tools/release_check.py` on the index.
   The guard catches common leaks, not every secret. Audit history separately.
3. Archive the reviewed commit with git archive. Build a wheel from that archive with
   pip wheel --no-deps. Verify archive contents and SHA-256 checksums. Install outside
   the checkout, repeat the README smoke test and verify the Lua resource.
4. Validate the generated example with the SmartThings CLI in build-only mode.
   Test the container without networking. Only run integration tests inside a
   disposable HA environment with a dedicated loopback MQTT broker.
5. Before deployment, test enrollment, capability registration, rule delivery,
   disconnects, duplicate suppression, reset handling and recovery on a dedicated
   hub. Qualify each device and firmware separately. Keep control disabled until reviewed.
