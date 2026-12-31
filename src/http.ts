/**
 * HTTP transport selection. Node's built-in fetch ignores HTTPS_PROXY /
 * HTTP_PROXY, so behind a proxy (corporate networks, sandboxes) every request
 * would fail. When a proxy variable is set we route requests through undici's
 * EnvHttpProxyAgent, which also honours NO_PROXY.
 */
import { EnvHttpProxyAgent, fetch as undiciFetch } from "undici";
import { SoundCloudError } from "./soundcloud/errors.js";
import type { FetchLike } from "./soundcloud/types.js";

const PROXY_VARS = ["HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"] as const;

export function proxyConfigured(env: NodeJS.ProcessEnv = process.env): boolean {
  return PROXY_VARS.some((name) => (env[name] ?? "").trim() !== "");
}

/** Accepts "host:port" like curl does. Returns undefined for anything undici cannot use (e.g. socks5://). */
function proxyUrl(value: string): string | undefined {
  const url = value.includes("://") ? value : `http://${value}`;
  return /^https?:\/\//i.test(url) && URL.canParse(url) ? url : undefined;
}

/**
 * Returns a proxy-aware fetch when a proxy is configured, otherwise undefined
 * (callers then use the global fetch). An unusable proxy value must neither
 * crash the server nor be bypassed silently, so then every request fails with
 * a message naming the variable (never its value: it may hold a password).
 */
export function createProxyFetch(
  env: NodeJS.ProcessEnv = process.env,
  log: (message: string) => void = () => {},
): FetchLike | undefined {
  const name = PROXY_VARS.find((n) => (env[n] ?? "").trim() !== "");
  if (!name) return undefined;
  const unusable = () => {
    const message = `${name} is set, but it is not a proxy address this server can use. It needs the form http://host:port (SOCKS proxies are not supported). Correct or remove ${name}, then restart.`;
    log(message);
    return async () => {
      throw new SoundCloudError(message);
    };
  };

  const proxy = proxyUrl((env[name] ?? "").trim());
  if (!proxy) return unusable();
  let dispatcher: EnvHttpProxyAgent;
  try {
    // One proxy for both: every SoundCloud request is https.
    dispatcher = new EnvHttpProxyAgent({
      httpProxy: proxy,
      httpsProxy: proxy,
      noProxy: [env.NO_PROXY, env.no_proxy].find((v) => v && v.trim() !== ""),
    });
  } catch {
    return unusable();
  }
  log(`using the proxy from ${name}`);
  const proxied = (input: string | URL, init?: RequestInit) =>
    undiciFetch(input, { ...(init as object), dispatcher } as Parameters<typeof undiciFetch>[1]);
  return proxied as unknown as FetchLike;
}
