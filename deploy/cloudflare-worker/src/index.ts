interface Env {
  ORIGIN_URL: string;
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const origin = (env.ORIGIN_URL || "").trim().replace(/\/+$/, "");
    if (!origin || origin.includes("REPLACE-WITH-YOUR-SPACE")) {
      return new Response(
        JSON.stringify({
          error: "ORIGIN_URL is not configured.",
          hint: "Set ORIGIN_URL in deploy/cloudflare-worker/cloudflare.config.ts to your https://<user>-citypulse.hf.space URL and redeploy.",
        }),
        { status: 500, headers: { "content-type": "application/json; charset=utf-8" } }
      );
    }

    const incomingUrl = new URL(request.url);
    const targetUrl = new URL(incomingUrl.pathname + incomingUrl.search, origin);

    const headers = new Headers(request.headers);
    headers.set("host", targetUrl.host);
    headers.set("x-forwarded-host", incomingUrl.host);
    headers.set("x-forwarded-proto", incomingUrl.protocol.replace(":", ""));

    const isStaticAsset =
      request.method === "GET" && incomingUrl.pathname.startsWith("/assets/");

    const init: RequestInit & { cf?: Record<string, unknown> } = {
      method: request.method,
      headers,
      redirect: "follow",
    };

    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = request.body;
    }

    if (isStaticAsset) {
      init.cf = { cacheEverything: true, cacheTtl: 3600 };
    }

    const upstream = await fetch(targetUrl.toString(), init);
    const responseHeaders = new Headers(upstream.headers);

    if (isStaticAsset && upstream.ok) {
      responseHeaders.set("cache-control", "public, max-age=3600");
    }

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders,
    });
  },
};
