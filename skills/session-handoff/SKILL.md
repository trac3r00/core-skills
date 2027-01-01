---
name: session-handoff
description: Carries work context between AI agent clients. Reads session logs from every installed client's native store (Claude Code JSONL projects, Codex rollout JSONL, OpenCode SQLite, Gemini CLI chats), and produces a portable handoff briefing — what was asked, what was done, files touched, last state — so a session in one client can continue work started in another. Use when switching clients mid-task ("bring everything I worked on in Codex into this Claude session"), resuming after days away, or auditing what any client did recently.
when_to_use: You worked on something in one agent client and want to continue in another, or need a cross-client inventory of recent sessions for a directory. NOT a live sync — it reads completed local logs; nothing is uploaded anywhere.
version: 1.0.0
license: MIT
metadata:
  agentskills:
    tags: [sessions, handoff, interop, context, multi-agent]
---

# Session Handoff

One machine, many agent clients, one work history. `session_handoff.py` reads
each client's native session store read-only and turns recent work into a
briefing the current client can consume.

## Commands

```bash
python3 scripts/session_handoff.py list                       # recent sessions, all clients
python3 scripts/session_handoff.py list --cwd $(pwd)          # only sessions about this project
python3 scripts/session_handoff.py show claude:a3f7e0b9       # one session's turns + files
python3 scripts/session_handoff.py handoff --cwd $(pwd)       # markdown briefing to stdout
python3 scripts/session_handoff.py handoff --since 7 --sessions 8 --out HANDOFF.md
```

All commands accept `--json` for machine-readable output.

## Resume checkpoint (opt-in)

Session logs show what was said, not what was verified. When you pause work you
will return to (A → B → A), write what a resumer needs into a JSON file and pass
it explicitly:

```bash
python3 scripts/session_handoff.py handoff --cwd /path/to/a --checkpoint a.json
```

```json
{
  "cwd": "/path/to/a",
  "last_verified_evidence": ["input validation tests passed"],
  "open_items": ["export result not checked"],
  "next_action": "check that empty input creates no export file",
  "uncertain_effects": ["upload request sent, no confirmation received"]
}
```

- Fill it only from what you checked or did. Do not infer it from the logs. List
  anything whose outcome is unknown under `uncertain_effects`.
- All five fields are required; write `[]` when a list has nothing. Limits: 64 KiB,
  20 items per list, 500 characters per single-line string.
- `--cwd` is required and must be the checkpoint's `cwd` (absolute). A session
  whose recorded directory is outside it is left out.
- Markdown output gains a `## Resume checkpoint` section above the sessions.
  `--json` output becomes `{"checkpoint": {...}, "sessions": [...]}`. Without
  `--checkpoint` both formats are as before.
- A rejected checkpoint exits 2 and writes nothing: unreadable, not JSON, missing,
  unknown or duplicate fields, wrong types, control or invisible format characters
  (including the joiner inside combined emoji), common credential
  formats (a shape check, not a secret scanner), a `next_action` worded like an
  uncertain effect (ignoring case and spacing), or another project's `cwd`.
- The tool sends nothing and does not act on the checkpoint. Before repeating an
  uncertain effect, the resuming agent confirms its outcome.
- `--since` still applies: with no matching session the command exits 1 and
  prints no checkpoint, so raise `--since` after a long pause.

## Typical flow

You worked in Codex yesterday; today you open Claude Code (or any client) and
ask it to continue:

1. `handoff --cwd <project>` produces the briefing: per session, the user asks,
   the last assistant state, and the files it touched.
2. Paste the briefing (or `--out HANDOFF.md` and reference the file) into the
   current session.
3. The current agent reads it and picks up where the other client stopped.

An agent running this skill should execute step 1 itself and ingest the output
directly instead of asking the user to paste it.

## Session stores read (read-only, local, nothing uploaded)

| Client | Store | Format |
|---|---|---|
| Claude Code | `~/.claude/projects/<slug>/*.jsonl` | JSONL events (user/assistant/tool_use) |
| Codex | `~/.codex/sessions/**/rollout-*.jsonl` | JSONL (session_meta, response_item) |
| OpenCode / OMO | `~/.local/share/opencode/opencode.db` | SQLite (session, message, part) |
| Gemini CLI | `~/.gemini/tmp/<hash>/chats/*.json` | JSON chat logs |

Missing stores are skipped silently. Command/hook noise (slash-command
wrappers, task notifications, skill-load banners) is filtered so the briefing
holds real work, not harness chatter.

## Semantics

- `--cwd` matches sessions whose working directory is the target or inside it
  (never a parent — a session about `~` is not a session about your project).
- `show <provider>:<id-prefix>` resolves any unambiguous id prefix.
- The OpenCode reader also covers OMO/Senpi sessions (same store).
- Older sessions: raise `--since` (days); `list` searches up to a year for
  `show` resolution.
