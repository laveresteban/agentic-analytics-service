Repository Copilot Command Access

This file documents that the repository owner has opted in to allow Copilot agents to run commands for this project.

What this does
- Signals consent for agents (local or cloud) that inspect repo metadata before executing commands.
- Serves as a human-readable record stored in .copilot/ to make the opt-in explicit.

Security notes
- Granting command access can execute arbitrary commands. Only enable for trusted projects.
- Never store credentials or secrets in the repository. Use environment variables or secret managers.
- To revoke: delete this file and any copilot-setup-steps.yml entries, and restart any running agents.

How to use
- This repo contains copilot-setup-steps.yml at the repository root with allow_commands: true and repo-wide access enabled.
- Some Copilot agents will look for that file; others may require manual acceptance in the UI.

This project is intended for learning AI agentic and AI-assisted systems in a useful data/analytics service.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>
