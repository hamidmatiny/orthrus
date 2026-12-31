// Checks which Claude Code version is installed; the headless arguments are built elsewhere
// (ADR-0045 F12 negative).
import { spawnSync } from "node:child_process";

export function headlessArgs(prompt: string): string[] {
  return ["-p", prompt, "--output-format", "json"];
}

export function installedVersion(): string {
  const args = ["--version"];
  const result = spawnSync("claude", args, { encoding: "utf-8" });
  return result.stdout.trim();
}
