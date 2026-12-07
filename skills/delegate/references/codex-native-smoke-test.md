# Codex native delegation smoke test

Run this from the Codex session you want to check. Use an `ops` task that reads
the first heading in `README.md`. A passing run includes a real native tool call,
the expected heading and checkout identity, and a clean native attempt record.
Use the same shell for the command blocks or carry the variable values forward.

1. Inspect the session's direct `spawn_agent` tool or equivalent. Confirm it can
   inherit the exact model and share the current checkout with the configured
   permissions. The example uses the normal `ops` workspace-write sandbox and
   a task that only reads. If you cannot establish a match, report the missing
   capability before reserving an attempt.
2. Prepare a temporary config with a single candidate. Substitute the active
   inherited model if it differs from the tested GPT-6.2 Sol.

   ```bash
   probe_dir=$(mktemp -d)
   mkdir -p "$probe_dir/.codex/agent-stack"
   delegate_bin="$HOME/.codex/agent-stack/bin/agent-stack-delegate"
   cat > "$probe_dir/.codex/agent-stack/delegation.json" <<'JSON'
   {"roles":{"ops":[{"harness":"codex","model":"gpt-6.2-sol","sandbox":"workspace-write"}]}}
   JSON

   checkout=$(git rev-parse --show-toplevel)
   branch=$(git branch --show-current)
   head=$(git rev-parse HEAD)
   cat > "$probe_dir/handoff.md" <<EOF
   [SUBAGENT TASK]
   Verify checkout $checkout, branch $branch, and HEAD $head before reading.
   On a mismatch, report BLOCKED and stop. Otherwise report the first heading
   of README.md and the verified checkout identity. Do not write files.
   EOF

   "$delegate_bin" route --home "$probe_dir" --orchestrator codex --role ops \
     --cwd "$checkout" --task "Read the first README heading" > "$probe_dir/route.json"
   cat "$probe_dir/route.json"
   ```

3. Confirm the route returned `ok` with the expected Codex candidate and that
   the branch and HEAD still match the handoff. Reserve the attempt.

   ```bash
   "$delegate_bin" native-begin --home "$probe_dir" --orchestrator codex \
     --role ops --cwd "$checkout" --handoff "$probe_dir/handoff.md" \
     --selection "$probe_dir/route.json"
   ```

4. After `native-begin` reports `running`, call the native tool with the
   handoff text. Use model inheritance where the match is known. Follow the
   native pre-dispatch gate in `codework`. Verify the returned identity and
   compare the heading with the checkout yourself.
5. Record the actual outcome. Use `success` only after verifying the result.
   Otherwise use `failed` or `blocked`, as appropriate.

   ```bash
   "$delegate_bin" native-finish --handoff "$probe_dir/handoff.md" --outcome success
   cat "$probe_dir/handoff.md.native.json"
   ```

The smoke test passes when the record reports `status: success` and
`dirty_workspace: false`. The single candidate isolates the native lifecycle
from jev routing. To validate an installed role, route using the installed config
and repeat the eligibility check for its selected model, effort, and permissions.
