// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { randomUUID } from "node:crypto";

const MAX_BODY_BYTES = 10 * 1024 * 1024 + 64 * 1024;
const ALLOWED_PREFIXES = ["api/v1/sources", "api/v1/conversations", "api/v1/workspace"];
const METHODS = new Set(["GET", "POST", "DELETE"]);

type RouteContext = { params: Promise<{ path: string[] }> };

function safeRoute(path: string[]): string {
  return path.slice(0, 3).join("/");
}

function safeUpstreamUrl(target: URL, resourcePath: string, route: string): string {
  const expectedPath = `/${resourcePath}`;
  const safePath = `/${route}${resourcePath === route ? "" : "/[redacted]"}`;
  const basePath = target.pathname.endsWith(expectedPath) ? "" : "/[configured-base-path]";
  return `${target.origin}${basePath}${safePath}`;
}

function upstreamErrorCategory(error: unknown): string {
  if (error instanceof DOMException && error.name === "TimeoutError") return "timeout";

  let code: unknown;
  if (typeof error === "object" && error !== null) {
    if ("code" in error) code = error.code;
    if (typeof code !== "string" && "cause" in error) {
      const cause = error.cause;
      if (typeof cause === "object" && cause !== null && "code" in cause) code = cause.code;
    }
  }

  const categories: Record<string, string> = {
    ECONNREFUSED: "connection_refused",
    ECONNRESET: "connection_reset",
    EAI_AGAIN: "dns_temporary_failure",
    ENOTFOUND: "host_not_found",
    ETIMEDOUT: "connection_timeout",
    UND_ERR_CONNECT_TIMEOUT: "connection_timeout",
  };
  if (typeof code === "string" && categories[code]) return categories[code];
  return error instanceof TypeError ? "fetch_type_error" : "upstream_request_failed";
}

function logProxy(entry: Record<string, string | number>) {
  console.info(`[backend-proxy] ${JSON.stringify(entry)}`);
}

async function readBoundedBody(request: Request): Promise<Uint8Array | null> {
  if (!request.body) return null;
  const declaredLength = Number(request.headers.get("content-length"));
  if (Number.isFinite(declaredLength) && declaredLength > MAX_BODY_BYTES) {
    throw new RangeError("request_too_large");
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > MAX_BODY_BYTES) {
      await reader.cancel();
      throw new RangeError("request_too_large");
    }
    chunks.push(value);
  }
  const body = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

async function proxy(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const resourcePath = path.join("/");
  const route = safeRoute(path);
  const suppliedRequestId = request.headers.get("x-request-id") ?? "";
  const requestId = /^[A-Fa-f0-9-]{1,64}$/.test(suppliedRequestId)
    ? suppliedRequestId
    : randomUUID();
  if (
    !METHODS.has(request.method) ||
    path.some((part) => !/^[A-Za-z0-9._-]+$/.test(part) || part === "." || part === "..") ||
    !ALLOWED_PREFIXES.some((prefix) => resourcePath === prefix || resourcePath.startsWith(`${prefix}/`))
  ) {
    return Response.json(
      { error: { code: "not_found", message: "The requested endpoint was not found." } },
      { status: 404, headers: { "Cache-Control": "no-store" } },
    );
  }

  const configuredUrl = process.env.CAREERLENS_API_URL;
  const backendUrl = configuredUrl ?? (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");
  const configSource = configuredUrl === undefined ? "development_default" : "CAREERLENS_API_URL";
  if (!backendUrl) {
    logProxy({ event: "failure", requestId, method: request.method, route, configSource, errorCategory: "upstream_not_configured" });
    return Response.json(
      { error: { code: "backend_unavailable", message: "The service is not configured." } },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }

  let body: Uint8Array | null;
  try {
    body = request.method === "GET" || request.method === "DELETE"
      ? null
      : await readBoundedBody(request);
  } catch (error) {
    if (error instanceof RangeError) {
      logProxy({ event: "failure", requestId, method: request.method, route, configSource, errorCategory: "request_body_too_large" });
      return Response.json(
        { error: { code: "request_too_large", message: "The request exceeds the allowed size." } },
        { status: 413, headers: { "Cache-Control": "no-store" } },
      );
    }
    logProxy({ event: "failure", requestId, method: request.method, route, configSource, errorCategory: "request_body_read_failed" });
    return Response.json(
      { error: { code: "backend_unavailable", message: "The service could not be reached." } },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }

  const headers = new Headers();
  for (const name of ["authorization", "content-type", "accept"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set("x-request-id", requestId);

  let target: URL;
  try {
    target = new URL(resourcePath + new URL(request.url).search, `${backendUrl.replace(/\/$/, "")}/`);
  } catch {
    logProxy({ event: "failure", requestId, method: request.method, route, configSource, errorCategory: "invalid_upstream_url" });
    return Response.json(
      { error: { code: "backend_unavailable", message: "The service could not be reached. Try again." } },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }

  const upstreamUrl = safeUpstreamUrl(target, resourcePath, route);
  logProxy({ event: "request", requestId, method: request.method, route, configSource, upstreamUrl });
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: body as BodyInit | null,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(125_000),
    });
    logProxy({ event: "response", requestId, method: request.method, route, upstreamUrl, status: upstream.status });
    const responseHeaders = new Headers({ "Cache-Control": "no-store" });
    responseHeaders.set("X-Request-ID", requestId);
    const contentType = upstream.headers.get("content-type");
    if (contentType) responseHeaders.set("content-type", contentType);
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch (error) {
    logProxy({ event: "failure", requestId, method: request.method, route, upstreamUrl, errorCategory: upstreamErrorCategory(error) });
    return Response.json(
      { error: { code: "backend_unavailable", message: "The service could not be reached. Try again." } },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
