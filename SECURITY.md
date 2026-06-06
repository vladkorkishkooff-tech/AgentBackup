# Security Policy

AgentBackup runs backup commands, SSH operations, GPG encryption, and user-configured scripts. Security reports are welcome and should be handled responsibly.

## Supported Scope

Security-relevant areas include:

- Unsafe command construction or shell injection.
- Secret exposure in logs, documentation, Docker configuration, or examples.
- Incorrect handling of SSH keys, GPG key files, scripts, or backup paths.
- Permission issues around generated archives, logs, or SQLite state.
- Behavior that could delete or overwrite files outside the intended backup workflow.

Out of scope:

- Attacks that require full local administrator/root control of the machine running the agent.
- Issues in third-party tools such as SSH, rsync, tar, robocopy, PowerShell, GPG, or Docker unless AgentBackup misuses them.
- Missing enterprise features such as centralized secret management, access control, malware scanning, or immutable storage.

## Reporting

Please do not open a public GitHub issue for a suspected vulnerability.

Report privately by contacting the repository maintainer through the GitHub profile for `vladkorkishkooff-tech`. Include:

- A clear description of the issue.
- Reproduction steps or proof of concept.
- Affected platform and backend.
- Expected impact.
- Any safe mitigation you have identified.

The maintainer should acknowledge reports as soon as practical, investigate, and coordinate disclosure once a fix or mitigation is available.

## Operational Guidance

- Keep `.env`, SSH private keys, GPG private keys, logs, databases, and backup archives out of Git.
- Use dedicated least-privilege SSH keys where possible.
- Review configured scripts before enabling them.
- Validate restores regularly; backup creation is not the same as restore assurance.
