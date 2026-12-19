import { spawn } from "node:child_process";

const adjudicator = "__AGENT_STACK_ADJUDICATOR__";
const prefix = "agent-stack jev: ";

export default function register(pi: any) {
  pi.on("tool_call", async (event: any, ctx: any) => {
    const timeout = Number(process.env.AGENT_STACK_OMP_TIMEOUT_MS ?? 25000);
    const limit = Number.isFinite(timeout) && timeout > 0 ? Math.min(timeout, 25000) : 25000;
    const result = await new Promise<{ stdout: string; stderr: string; error?: string }>((resolve) => {
      let stdout = "", stderr = "", settled = false;
      const finish = (error?: string) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve({ stdout, stderr, error });
      };
      const child = spawn(process.env.AGENT_STACK_OMP_PYTHON || "python3", ["-I", process.env.AGENT_STACK_OMP_ADJUDICATOR || adjudicator, "--omp"], { stdio: ["pipe", "pipe", "pipe"] });
      const timer = setTimeout(() => { child.kill("SIGKILL"); finish(`timeout after ${limit}ms`); }, limit);
      child.stdout.on("data", (chunk) => { stdout += chunk.toString(); });
      child.stderr.on("data", (chunk) => { stderr = (stderr + chunk.toString()).slice(-500); });
      child.on("error", (error) => finish(`spawn error: ${error.message}`));
      child.stdin.on("error", (error) => finish(`stdin error: ${error.message}`));
      child.on("close", (code, signal) => finish(code === 0 ? undefined : `exit code ${code}${signal ? ` (signal ${signal})` : ""}`));
      child.stdin.end(JSON.stringify({tool_name: event.toolName, tool_input: event.input, cwd: ctx.cwd}));
    });
    const block = (reason: string) => ({ block: true, reason: prefix + reason + (result.stderr.trim() ? `; stderr: ${result.stderr.trim()}` : "") });
    if (result.error) return block(result.error);
    let verdict: any;
    try { verdict = JSON.parse(result.stdout); } catch (error) { return block(`parse error: ${String(error)}`); }
    if (verdict?.decision === "allow") return undefined;
    if (verdict?.decision === "deny") return block(String(verdict.reason || "denied"));
    if (verdict?.decision === "ask") {
      const reason = String(verdict.reason || "approval required");
      if (!ctx.hasUI) return block(`${reason}; no UI available for approval`);
      try {
        if (await ctx.ui.confirm("agent-stack jev", reason) === true) return undefined;
        return block(`${reason}; approval declined`);
      } catch (error) { return block(`${reason}; confirmation error: ${String(error)}`); }
    }
    return block(`unknown decision: ${String(verdict?.decision)}`);
  });
}
