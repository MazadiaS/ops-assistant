import { afterEach, beforeEach, describe, expect, it, test, vi } from "vitest";

import type * as Client from "@/lib/api-client";

let client: typeof Client;
type Answer = Response | Error | ((request: Request, signal: AbortSignal) => Promise<Response>);
let answers: Record<string, Answer[]>;
let sent: { path: string; authorization: string | null; language: string | null; body: string }[];

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const token = (value: string, userId = "dana", expiresIn = 900) =>
  json({ access_token: value, token_type: "bearer", expires_in: expiresIn, user_id: userId });
const refused = () => json({ error: { code: "unauthorized", message: "Please sign in." } }, 401);

beforeEach(async () => {
  // It remembers the session, so every test gets a new one.
  vi.resetModules();
  client = await import("@/lib/api-client");
  answers = {};
  sent = [];
  vi.stubGlobal("fetch", async (request: Request, { signal }: { signal: AbortSignal }) => {
    const path = new URL(request.url).pathname.replace("/api/v1", "");
    const [authorization, language] = ["authorization", "accept-language"].map((name) =>
      request.headers.get(name),
    ) as [string | null, string | null];
    sent.push({ path, authorization, language, body: await request.text() });
    const answer = answers[path]?.shift();
    if (!answer) throw new Error(`Nobody expected a request to ${path}`);
    if (answer instanceof Error) throw answer;
    return typeof answer === "function" ? answer(request, signal) : answer;
  });
});

afterEach(() => vi.useRealTimers());

const load = () => client.unwrap(client.api.GET("/api/v1/auth/me"));

/** What becomes of each try to send a file. Returns who sent it, and in which language. */
function uploadsEnd(...ends: (number | "broken")[]) {
  const senders: string[] = [];
  const languages: string[] = [];
  vi.stubGlobal(
    "XMLHttpRequest",
    class {
      upload = {};
      status = 0;
      response: unknown = null;
      onload = () => {};
      onerror = () => {};
      open() {}
      setRequestHeader(name: string, value: string) {
        if (name === "Authorization") senders.push(value);
        if (name === "Accept-Language") languages.push(value);
      }
      send() {
        const end = ends.shift();
        if (typeof end !== "number") return this.onerror();
        this.status = end;
        this.response = end < 300 ? { id: "d1" } : { error: { code: "unauthorized", message: "Sign in." } };
        this.onload();
      }
    },
  );
  return { senders, languages };
}
const upload = () =>
  client.uploadFile("/api/v1/knowledge", new File(["text"], "a.txt"), { onProgress: () => {} });

test("the server is asked in the language of the page", async () => {
  const { speaker, speakLike } = await import("@/lib/speak");
  client.acceptToken(await token("one").json());
  answers = { "/auth/me": [json({ ok: 1 }), json({ ok: 1 }), new TypeError("Failed to fetch")] };
  await load();
  speakLike(
    speaker("ru", { "The server can’t be reached. Check your connection and try again.": "Нет связи." }),
  );
  await load();
  expect(sent.map(({ language }) => language)).toEqual(["en", "ru"]);
  const { languages } = uploadsEnd(202);
  await upload();
  expect(languages).toEqual(["ru"]);
  // Without the server, the page has to say itself what is wrong.
  await expect(load()).rejects.toMatchObject({ message: "Нет связи." });
});

describe("the session", () => {
  it("is renewed once, however many requests need it at the same moment", async () => {
    answers = {
      "/auth/refresh": [token("new")],
      "/auth/me": Array.from({ length: 5 }, () => json({ ok: 1 })),
    };
    await Promise.all(Array.from({ length: 5 }, load));
    expect(sent.filter(({ path }) => path === "/auth/refresh")).toHaveLength(1);
    expect(sent.filter(({ authorization }) => authorization === "Bearer new")).toHaveLength(5);
  });

  it("is renewed when the server refuses it, and the request is repeated with its content", async () => {
    client.acceptToken(await token("old").json());
    answers = { "/tasks": [refused(), json({ id: "t1" }, 201)], "/auth/refresh": [token("new")] };
    const created = await client.unwrap(
      client.api.POST("/api/v1/tasks", { body: { title: "Printer" } as never }),
    );
    expect(created).toEqual({ id: "t1" });
    expect(sent.map(({ path, authorization }) => [path, authorization])).toEqual([
      ["/tasks", "Bearer old"],
      ["/auth/refresh", null],
      ["/tasks", "Bearer new"],
    ]);
    expect(sent[2]!.body).toBe(sent[0]!.body);
  });

  it("is over when it cannot be renewed", async () => {
    const goodbye = vi.fn();
    client.setSignedOutHandler(goodbye);
    answers = { "/auth/refresh": [refused()] };
    await expect(load()).rejects.toMatchObject({ status: 401 });
    expect(goodbye).toHaveBeenCalledExactlyOnceWith("ended");
  });

  it("is not over because the server has a problem", async () => {
    const goodbye = vi.fn();
    client.setSignedOutHandler(goodbye);
    answers = {
      "/auth/refresh": [json({ error: { code: "unavailable", message: "Later" } }, 503), token("new")],
      "/auth/me": [json({ ok: 1 })],
    };
    await expect(load()).rejects.toMatchObject({ status: 503, message: "Later" });
    expect(goodbye).not.toHaveBeenCalled();
    await expect(load()).resolves.toEqual({ ok: 1 });
  });

  it("never sends anything in the name of somebody who has signed in meanwhile", async () => {
    const goodbye = vi.fn();
    client.setSignedOutHandler(goodbye);
    client.acceptToken(await token("old", "dana", 0).json());
    answers = { "/auth/refresh": [token("theirs", "renee")] };
    await expect(load()).rejects.toMatchObject({ code: "replaced" });
    expect(goodbye).toHaveBeenCalledExactlyOnceWith("replaced");
    expect(sent.map(({ path }) => path)).toEqual(["/auth/refresh"]);
  });
});

describe("a server that does not answer as it should", () => {
  beforeEach(async () => client.acceptToken(await token("good").json()));

  it("cannot be reached", async () => {
    answers = { "/auth/me": [new TypeError("fetch failed")] };
    await expect(load()).rejects.toMatchObject({ status: 0, code: "offline" });
  });

  it("is restarting, when only the proxy is there", async () => {
    const page = new Response("<h1>502 Bad Gateway</h1>", {
      status: 502,
      headers: { "content-type": "text/html" },
    });
    answers = { "/auth/me": [page] };
    await expect(load()).rejects.toMatchObject({
      code: "unavailable",
      message: expect.stringMatching("restarting"),
    });
  });

  it("takes too long", async () => {
    vi.useFakeTimers();
    answers = {
      "/auth/me": [
        (_, signal) =>
          new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason))),
      ],
    };
    const result = expect(load()).rejects.toMatchObject({ code: "timeout" });
    await vi.advanceTimersByTimeAsync(20_001);
    await result;
  });

  test("messages of the server are shown, anything else is not", () => {
    expect(
      client.messageOf(client.toApiError(409, { error: { code: "busy", message: "One moment." } })),
    ).toBe("One moment.");
    expect(client.messageOf(client.toApiError(500, null))).toMatch(/^Something went wrong/);
    expect(client.messageOf(new TypeError("x is undefined"))).toMatch(/^Something went wrong/);
  });
});

describe("a stream of events", () => {
  const text = "ä €uro 😀 \u2028 and \\n";
  const source = `: ping\n\nevent: text.delta\ndata: ${JSON.stringify({ text })}\n\n: ping\n\nevent: run.finished\ndata: {"status":"idle"}\n\nevent: cut\ndata: {"of`;

  const streamOf = (size: number, cancel = vi.fn()) => {
    const bytes = new TextEncoder().encode(source);
    let at = 0;
    return new ReadableStream<Uint8Array>({
      pull(controller) {
        if (at >= bytes.length) controller.close();
        else controller.enqueue(bytes.slice(at, (at += size)));
      },
      cancel,
    });
  };

  test.each([1, 2, 3, 7, 1_000])("is read right in pieces of %d bytes", async (size) => {
    const events = [];
    for await (const event of client.parseEvents(streamOf(size))) events.push(event);
    expect(events).toEqual([
      { event: "text.delta", data: { text } },
      { event: "run.finished", data: { status: "idle" } },
    ]);
  });

  it("is closed when nobody wants to read on", async () => {
    const cancelled = vi.fn();
    const events = client.parseEvents(streamOf(10, cancelled));
    await events.next();
    await events.return(undefined);
    expect(cancelled).toHaveBeenCalledOnce();
  });
});

describe("an upload", () => {
  beforeEach(async () => client.acceptToken(await token("old").json()));

  it("is sent again when the token has just ended", async () => {
    const { senders } = uploadsEnd(401, 202);
    answers = { "/auth/refresh": [token("new")] };
    await expect(upload()).resolves.toEqual({ id: "d1" });
    expect(senders).toEqual(["Bearer old", "Bearer new"]);
  });

  // Safari does not show an answer that comes before the whole file is there.
  it("finds out that it was the token when the connection only broke", async () => {
    const { senders } = uploadsEnd("broken", 202);
    answers = { "/auth/me": [refused(), json({ ok: 1 })], "/auth/refresh": [token("new")] };
    await expect(upload()).resolves.toEqual({ id: "d1" });
    expect(senders).toEqual(["Bearer old", "Bearer new"]);
  });

  it("says that the session is over, not that there is no connection", async () => {
    const goodbye = vi.fn();
    client.setSignedOutHandler(goodbye);
    uploadsEnd("broken");
    answers = { "/auth/me": [refused()], "/auth/refresh": [refused()] };
    await expect(upload()).rejects.toMatchObject({ status: 401 });
    expect(goodbye).toHaveBeenCalledExactlyOnceWith("ended");
  });

  it.each([
    ["the server cannot be reached", () => new Error("offline")],
    ["only this connection broke", () => json({ ok: 1 })],
  ])("is not repeated when %s", async (_, answer) => {
    const { senders } = uploadsEnd("broken");
    answers = { "/auth/me": [answer()] };
    await expect(upload()).rejects.toMatchObject({ code: "offline" });
    expect(senders).toHaveLength(1);
  });
});
