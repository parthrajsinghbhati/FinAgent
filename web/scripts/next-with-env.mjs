import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { parseEnv } from "node:util";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const rootEnv = fileURLToPath(new URL("../../.env", import.meta.url));
const env = { ...process.env };

// Clerk reads these values when its Next.js SDK initializes. Load only the
// web-specific settings before Next starts, rather than inside next.config.
if (existsSync(rootEnv)) {
  const values = parseEnv(readFileSync(rootEnv, "utf8"));
  for (const key of ["NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY", "CLERK_AUTHORIZED_PARTIES"]) {
    if (!env[key] && values[key]) env[key] = values[key];
  }
}

const args = process.argv.slice(2);
if (args[0] === "dev" && !args.some((arg) => arg === "-H" || arg === "--hostname" || arg.startsWith("--hostname="))) {
  args.push("--hostname", "localhost");
}
const child = spawn(process.execPath, [require.resolve("next/dist/bin/next"), ...args], {
  env,
  stdio: "inherit",
});
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.once(signal, () => child.kill(signal));
}
child.on("exit", (code, signal) => {
  process.exitCode = code ?? (signal === "SIGINT" ? 130 : 1);
});
