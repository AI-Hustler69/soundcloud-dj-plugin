export class SoundCloudError extends Error {
  constructor(
    message: string,
    readonly status?: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "SoundCloudError";
  }
}

export class AuthError extends SoundCloudError {
  constructor(message: string, status?: number) {
    super(message, status, "auth");
    this.name = "AuthError";
  }
}

export class RateLimitError extends SoundCloudError {
  constructor(
    message: string,
    readonly retryAfterSeconds?: number,
  ) {
    super(message, 429, "rate_limited");
    this.name = "RateLimitError";
  }
}

export class NotFoundError extends SoundCloudError {
  constructor(message: string) {
    super(message, 404, "not_found");
    this.name = "NotFoundError";
  }
}

export class InputError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InputError";
  }
}

/** Give up on a request (headers and body) after this long instead of hanging the tool call. */
export const REQUEST_TIMEOUT_MS = 20_000;

export const SERVER_TROUBLE_HINT = "SoundCloud is having problems right now. Try again in a few minutes.";

/**
 * "fetch failed" hides the real reason (DNS, refused, proxy, TLS), sometimes
 * several `cause` levels down. Returns the reason plus what the user can do.
 */
export function describeNetworkError(err: unknown): string {
  if (err instanceof SoundCloudError) return err.message;
  const parts: string[] = [];
  let e = err as { name?: string; message?: string; code?: unknown; cause?: unknown } | undefined;
  for (let depth = 0; e && depth < 5; depth++) {
    if (e.name === "TimeoutError") {
      return `no answer within ${REQUEST_TIMEOUT_MS / 1000} seconds. Check your internet connection, VPN or proxy, then try again.`;
    }
    // undici's own codes (UND_ERR_ABORTED…) say less than the message next to them.
    const code = typeof e.code === "string" && !e.code.startsWith("UND_ERR") ? e.code : undefined;
    const part = depth === 0 ? e.message : (code ?? e.message);
    if (part && !parts.some((p) => p.includes(part))) parts.push(part);
    e = e.cause as typeof e;
  }
  const [base = String(err), ...causes] = parts;
  const detail = causes.length > 0 ? `${base} (${causes.join(": ")})` : base;
  const hint = detail.includes("407")
    ? "Your proxy asks for a login: check the user name and password in HTTPS_PROXY."
    : "Check your internet connection, VPN or proxy (HTTPS_PROXY), then try again.";
  return `${detail}. ${hint}`;
}

/** Reads a response body; a connection that breaks or stalls midway is a network error, not an empty body. */
export async function readBody(res: Response, source: string): Promise<string> {
  try {
    return await res.text();
  } catch (err) {
    throw new SoundCloudError(`Lost the connection to ${source}: ${describeNetworkError(err)}`);
  }
}

/** The useful part of an error response as ": detail", or "" for HTML pages and empty bodies. */
export async function errorDetail(res: Response): Promise<string> {
  let text = "";
  try {
    text = (await res.text()).trim();
  } catch {
    /* the HTTP status alone has to do */
  }
  if (text === "" || text.startsWith("<")) return "";
  try {
    const body = JSON.parse(text) as Record<string, unknown> | null;
    if (body && typeof body === "object") {
      text = [body.error, body.error_description, body.message].filter((v) => typeof v === "string" && v !== "").join(", ");
    }
  } catch {
    /* plain text */
  }
  return text ? `: ${truncate(text)}` : "";
}

/** Never let raw response bodies grow unbounded inside error messages. */
export function truncate(text: string, max = 300): string {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}
