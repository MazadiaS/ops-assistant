/**
 * Everything that talks to the backend goes through here.
 *
 * The access token lives in memory only. The refresh token is an HttpOnly cookie
 * that scripts cannot read, so a script injected into the page has nothing to steal.
 */
import createClient from "openapi-fetch";

import { spoken, type Plain } from "@/lib/speak";
import type { Token } from "@/types";
import type { paths } from "@/types/api";

/** An error whose message can be shown to people as it is. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const UNEXPECTED: Plain = "Something went wrong on our side. Please try again.";
const UNREACHABLE: Plain = "The server can’t be reached. Check your connection and try again.";
const TOO_SLOW: Plain = "The server takes too long to answer. Please try again in a moment.";
const RESTARTING: Plain = "The server is restarting. Please try again in a moment.";

const problem = (status: number, code: string, text: Plain) => new ApiError(status, code, spoken()(text));

/** How long to wait until an answer begins. */
const PATIENCE_MS = 20_000;
const EVENTS = "text/event-stream";

export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : spoken()(UNEXPECTED);
}

export function hasCode(error: unknown, code: string): error is ApiError {
  return error instanceof ApiError && error.code === code;
}

type ErrorBody = { error?: { code?: string; message?: string; details?: unknown } };

export function toApiError(status: number, body: unknown): ApiError {
  const error = (body as ErrorBody | undefined)?.error;
  return new ApiError(
    status,
    error?.code ?? "unknown",
    error?.message ?? spoken()(UNEXPECTED),
    error?.details,
  );
}

// --- The session --------------------------------------------------------------

/** The server no longer accepts our session, or somebody else has signed in in another tab. */
type Goodbye = "ended" | "replaced";

let token: { value: string; expiresAt: number } | null = null;
/** Whose data this tab shows. The cookie is shared by all tabs, and may be somebody else's by now. */
let owner: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSignedOut: ((why: Goodbye) => void) | null = null;

export function acceptToken(answer: Token) {
  token = { value: answer.access_token, expiresAt: Date.now() + answer.expires_in * 1000 };
  owner = answer.user_id;
}

export function forgetToken() {
  token = null;
}

export function setSignedOutHandler(handler: ((why: Goodbye) => void) | null) {
  onSignedOut = handler;
}

/**
 * Gets a new access token with the refresh cookie. False: nobody is signed in.
 * Callers at the same moment share one request, and the lock does the same
 * across tabs, because every refresh token works only once.
 */
export function refreshSession(): Promise<boolean> {
  refreshing ??= acrossTabs(async () => {
    const response = await reach(new Request(url("/api/v1/auth/refresh"), { method: "POST" }));
    if (response.ok) {
      const answer = (await response.json()) as Token;
      if (owner && answer.user_id !== owner) {
        // What was about to be sent would go out in the name of the wrong person.
        forgetToken();
        onSignedOut?.("replaced");
        throw problem(401, "replaced", "Somebody else has signed in in this browser.");
      }
      acceptToken(answer);
      return true;
    }
    if (response.status !== 401) throw toApiError(response.status, await response.json().catch(() => null));
    forgetToken();
    return false;
  }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

function acrossTabs<T>(work: () => Promise<T>): Promise<T> {
  // Missing on plain http:// addresses other than localhost.
  return navigator.locks ? (navigator.locks.request("ops-refresh", work) as Promise<T>) : work();
}

/** A token that is still good for a while, for requests that cannot be repeated. */
export async function freshToken(): Promise<string> {
  if (!token || token.expiresAt < Date.now() + 30_000) {
    if (!(await refreshSession())) {
      onSignedOut?.("ended");
      throw problem(401, "unauthorized", "Your session has ended. Please sign in again.");
    }
  }
  return token!.value;
}

export async function authorizedFetch(request: Request): Promise<Response> {
  // A body can be read only once, and we may have to send it twice.
  const again = request.clone();
  request.headers.set("Authorization", `Bearer ${await freshToken()}`);
  const response = await reach(request);
  if (response.status !== 401) return response;

  forgetToken();
  again.headers.set("Authorization", `Bearer ${await freshToken()}`);
  return reach(again);
}

async function reach(request: Request): Promise<Response> {
  // Not what the browser prefers, but what is on the page.
  request.headers.set("Accept-Language", spoken().language);
  const stop = new AbortController();
  const passOn = () => stop.abort(request.signal.reason);
  if (request.signal.aborted) passOn();
  else request.signal.addEventListener("abort", passOn, { once: true });
  let late = false;
  // The assistant may think for a while before its first word, and has a button to stop it.
  const isPatient = request.headers.get("Accept") === EVENTS;
  const timer = isPatient
    ? undefined
    : setTimeout(() => {
        late = true;
        stop.abort();
      }, PATIENCE_MS);

  let response: Response;
  try {
    response = await fetch(request, { signal: stop.signal });
  } catch (error) {
    if (request.signal.aborted) throw error;
    throw late ? problem(0, "timeout", TOO_SLOW) : problem(0, "offline", UNREACHABLE);
  } finally {
    clearTimeout(timer);
  }
  // From a proxy in between, when the backend itself does not answer.
  if ([502, 503, 504].includes(response.status) && !isJson(response)) {
    throw problem(response.status, "unavailable", RESTARTING);
  }
  return response;
}

function isJson(response: Response): boolean {
  return response.headers.get("content-type")?.includes("json") ?? false;
}

// --- Typed requests -----------------------------------------------------------

function url(path: string): string {
  return new URL(
    path,
    typeof window === "undefined" ? "http://localhost" : window.location.origin,
  ).toString();
}

const baseUrl = url("").replace(/\/$/, "");

/** For pages that work without a session, such as signing in. */
export const publicApi = createClient<paths>({ baseUrl, fetch: reach });

export const api = createClient<paths>({ baseUrl, fetch: authorizedFetch });

/** The data of an answer, or an ApiError. */
export async function unwrap<T>(
  answer: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await answer;
  if (!response.ok) throw toApiError(response.status, error);
  return data as T;
}

// --- Streams and uploads --------------------------------------------------------

type AnyEvent = { event: PropertyKey; data: unknown };

/** POST, and then the server-sent events of the answer one by one. */
export async function* streamEvents<Event extends AnyEvent>(
  path: string,
  options: { body?: unknown; signal?: AbortSignal },
): AsyncGenerator<Event> {
  const response = await authorizedFetch(
    new Request(url(path), {
      method: "POST",
      headers: { Accept: EVENTS, "Content-Type": "application/json" },
      body: JSON.stringify(options.body ?? {}),
      signal: options.signal,
    }),
  );
  if (!response.ok || !response.body) {
    throw toApiError(response.status, await response.json().catch(() => null));
  }
  yield* parseEvents<Event>(response.body);
}

export async function* parseEvents<Event extends AnyEvent>(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<Event> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return;
      rest += decoder.decode(value, { stream: true });
      const frames = rest.split("\n\n");
      rest = frames.pop()!;
      for (const frame of frames) {
        // Lines that start with a colon only keep the connection open.
        // Not with a dot: it stops at the rarer line ends that a text may contain.
        const match = /^event: ([^\n]*)\ndata: ([^\n]*)$/.exec(frame);
        if (match) yield { event: match[1], data: JSON.parse(match[2]!) } as Event;
      }
    }
  } finally {
    // Also when the reader of the events stops early.
    await reader.cancel().catch(() => undefined);
  }
}

type UploadOptions = { fields?: Record<string, string>; onProgress: (fraction: number) => void };

export async function uploadFile<T>(path: string, file: File, options: UploadOptions): Promise<T> {
  const bearer = await freshToken();
  try {
    return await sendFile<T>(path, file, options, bearer);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // The token was still good when we looked, and ended just before the server did.
    if (error.status === 401) forgetToken();
    // The server says no before a large file has arrived. Safari then only reports a broken connection, so ask
    // for something small: that tells us whether it was the token, and if so, there is a new one afterwards.
    else if (error.code === "offline") await authorizedFetch(new Request(url("/api/v1/auth/me")));
    if (token?.value === bearer) throw error;
    return sendFile<T>(path, file, options, await freshToken());
  }
}

/** fetch() cannot report how much has been sent, so this uses the older interface. */
function sendFile<T>(path: string, file: File, options: UploadOptions, bearer: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", url(path));
    request.setRequestHeader("Authorization", `Bearer ${bearer}`);
    request.setRequestHeader("Accept-Language", spoken().language);
    request.responseType = "json";
    request.upload.onprogress = (event) =>
      event.lengthComputable && options.onProgress(event.loaded / event.total);
    request.onload = () =>
      request.status < 300
        ? resolve(request.response as T)
        : reject(toApiError(request.status, request.response));
    request.onerror = () => reject(problem(0, "offline", UNREACHABLE));
    const form = new FormData();
    for (const [name, value] of Object.entries(options.fields ?? {})) form.append(name, value);
    form.append("file", file);
    request.send(form);
  });
}
