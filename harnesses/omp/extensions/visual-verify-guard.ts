import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

export default function (pi: ExtensionAPI) {
  pi.on("tool_call", async (event, ctx) => {
    const model = ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : null;
    const guard = join(homedir(), ".omp", "agent-stack", "hooks", "visual-verify-guard.py");
    const result = spawnSync("python3", ["-I", guard, "--omp"], {
      input: JSON.stringify({tool_name: event.toolName, tool_input: event.input, model, cwd: ctx.cwd}),
      encoding: "utf8",
    });
    if (result.error || result.status !== 0) return {block: true, reason: `Visual verifier guard failed: ${result.error ?? result.stderr}`};
    if (!result.stdout.trim()) return;
    try {
      const response = JSON.parse(result.stdout);
      if (response.block === true && typeof response.reason === "string") return response;
    } catch { /* Invalid responses must fail closed. */ }
    return {block: true, reason: "Visual verifier guard returned an invalid response."};
  });
}
