# Trust boundaries

- Use trusted configuration and files only. External poll commands execute with the service account's rights.
- Keep keys, token files, broker credentials, snapshots, registries, generated drivers, journals and backups private. Use a dedicated account and restrictive filesystem permissions.
- Use a trusted LAN, restrict the TLS listener to the hub, and isolate the broker. An IP allowlist alone cannot authenticate a hub. Limit enrollment to supervised setup. Rotate installation material if exposed. Plan certificate replacement and driver regeneration before expiry.
- The broker is trusted. Restrict topic access with separate credentials and ACLs. Do not expose the listener or the broker to the Internet.
- Shadow mode may send telemetry to an isolated broker. Use synthetic data for tests. Do not run integration scripts against a live instance.
- Keep safety interlocks and shutdown policies outside the bridge. Check physical device state independently.
- The dashboard listens on loopback and has no login. Keep it off public networks, avoid port forwarding, and only load trusted UI builds. Give its process read access to the report without exposing the entire installation directory.

## Optional local setup

Only start `dashboard --setup-config` on a trusted, single-user host. Any process that
can reach the loopback service can read the setup token. Host, origin and token checks
guard against cross-site browser requests. They do not authenticate local users.
Use a private directory for the configuration, inventory and adjacent `.setup-backup`
file. The backup contains the entire previous configuration, including any credentials.
Reserve the `.setup-backup` and `.setup-lock` suffixes for this tool. Stop the dashboard
before editing files elsewhere. Use a separate working copy for a running installation.
The browser receives device names, fields, opaque row IDs and check results.
Setup does not contact platforms, install drivers, restart the receiver or grant control.

## Reporting

Use the repository's [private security report form](https://github.com/lteawoo/smartthings-bridge/security/advisories/new)
when available. If private reports are unavailable, request a private contact
channel in an issue without disclosing the problem. Include the affected
version, impact and minimal synthetic reproduction only in the private report.
Never include raw logs, identifiers, deployment files or generated packages.

## Enrollment

The initial request uses a fixed enrollment marker, the instance name and an
allowed network address. The server issues one shared key to the first matching
request within the enrollment window. Keep this exchange on an isolated,
trusted network. Confirm the intended hub has enrolled before connecting any
real sources. A copied database or backup may include the shared key. If the
wrong peer enrolled, stop the receiver and provision a fresh installation.
Remove the old driver and its rules through the installation's private channel.

Configuration and state require access controls on the host. Keep the private
data directory outside source control. Shadow mode blocks device commands
but still allows data publication and certain explicit provisioning operations.
Review every proposed hub or broker change separately.

## Local broker profiles

Use a private directory accessible only to the service owner. The optional setup screen writes a sibling `.brokers.json` file and private `mqtt-*` directories with **plaintext** password files and public CA certificates. Adding a profile writes these files immediately. Restoring a configuration does not delete profiles. Never commit or share them, discovery output or rule journals. Keep local connection details out of issue reports. Restrict discovery to a dedicated broker namespace. Review cleanup before enabling writes.

연결 설정은 서버의 설정 파일 옆에 `.brokers.json` 파일과 `mqtt-*` 폴더로 저장됩니다. **비밀번호는 별도 파일에 평문으로 저장됩니다.** 본인만 접근할 수 있는 폴더를 사용하세요. 연결을 추가하는 즉시 저장되며 설정을 되돌려도 남습니다. 연결 정보, 탐색 결과, 규칙 관리 파일을 공유하지 마세요. 외부 항목을 지우기 전에 정리 대상을 확인하세요.
