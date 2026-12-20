import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const RACINE = resolve(__dirname, "..", "..");

/** `python -m sga.iam ...` avec les variables de `../.env` (base locale de développement). */
export function iam(args: string[], entree?: string) {
  const env: Record<string, string> = {};
  for (const ligne of readFileSync(resolve(RACINE, ".env"), "utf-8").split(/\r?\n/)) {
    const m = /^\s*([A-Z0-9_]+)\s*=(.*)$/.exec(ligne);
    if (m) env[m[1]] = m[2].trim();
  }
  execFileSync("uv", ["run", "--no-sync", "python", "-m", "sga.iam", ...args], {
    cwd: resolve(RACINE, "backend"), env: { ...env, ...process.env }, input: entree, stdio: ["pipe", "ignore", "pipe"],
  });
}
