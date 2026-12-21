# Relay
Create a new public GitHub repository named relay-ndr after the challenge unlock. Extract these files at the repository root including .claude and .gitignore. Use a clean checkout to avoid overwriting local settings. Open a terminal in this folder and start Claude Code with claude. No extra plugin is required.

Paste this kickoff instruction

> Read CLAUDE.md and MASTER_PROMPT.md completely. Apply all five Relay project skills at their corresponding milestones. Act as the accountable technical lead. Build the pilot now, starting with one end-to-end lost-response case. Show the test evidence, then continue through the remaining milestones. Keep docs/status.md current. Ask only for a genuine external dependency or permission. Never publish, spend money or contact real customers without my approval.

For a new session

> Read CLAUDE.md, MASTER_PROMPT.md, docs/status.md and docs/evidence.md if present. Verify the current repository and resume from the highest-risk unfinished gate. Run tests and continue implementation.

For an independent final review

> /relay-release

Use /relay-reliability, /relay-dialogue, /relay-console and /relay-verify for targeted work. Each slash command goes directly into Claude Code. acceptance.csv contains test designs, not test results. The pilot data is intentionally excluded. The pack URL and TMS URL are in MASTER_PROMPT.md.
