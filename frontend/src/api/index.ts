import type { ApiClient } from "./client";
import { HttpApiClient } from "./http/httpClient";
import { MockApiClient } from "./mock/mockClient";

/**
 * Which backend the UI talks to:
 *  - `http` (default for `vite build` / `vite dev`): the real FastAPI under `/api/v1`, same origin.
 *  - `mock`: the in-browser prototype with sample data (`VITE_API_MODE=mock`, used by `build:single`).
 * A production bundle never carries demo credentials: the demo-accounts box renders only in mock mode.
 */
export type ApiMode = "http" | "mock";
export const apiMode: ApiMode = import.meta.env.VITE_API_MODE === "mock" ? "mock" : "http";
export const isMockApi = apiMode === "mock";

const client: ApiClient = isMockApi ? new MockApiClient() : new HttpApiClient(import.meta.env.VITE_API_BASE || "/api/v1");
export const api: ApiClient = client;

/** Prototype-only handle (reset sample data, persona events). Null in http mode. */
export const mockApi: MockApiClient | null = isMockApi ? (client as MockApiClient) : null;
/** Real-server-only handle (session-lost notifications). Null in mock mode. */
export const httpApi: HttpApiClient | null = isMockApi ? null : (client as HttpApiClient);

/** Other people work from other devices: lists and open orders re-poll at this interval. */
export const POLL_MS = isMockApi ? false : 15_000;
