/**
 * stdio entry point. Logs go to stderr only (stdout carries the MCP protocol).
 */
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { loadConfig, SERVER_NAME, SERVER_VERSION } from "./config.js";
import { createProxyFetch } from "./http.js";
import { createServer } from "./server.js";
import { REQUEST_TIMEOUT_MS } from "./soundcloud/errors.js";

async function main(): Promise<void> {
  const config = loadConfig();
  for (const warning of config.warnings) console.error(`[${SERVER_NAME}] ${warning}`);
  console.error(`[${SERVER_NAME}] v${SERVER_VERSION} starting in ${config.mode} mode`);

  const proxyFetch = createProxyFetch(process.env, (message) => console.error(`[${SERVER_NAME}] ${message}`));

  const server = createServer(config, { fetch: proxyFetch });
  await server.connect(new StdioServerTransport());

  const shutdown = () => {
    void server.close().finally(() => process.exit(0));
  };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
  // The client is gone. Idle, Node exits by itself; otherwise let running calls answer,
  // but never outlive the session because of a connection that hangs.
  process.stdin.once("end", () => {
    setTimeout(shutdown, REQUEST_TIMEOUT_MS + 5000).unref();
  });
}

main().catch((err: unknown) => {
  console.error(`[${SERVER_NAME}] fatal:`, err instanceof Error ? err.message : err);
  process.exit(1);
});
