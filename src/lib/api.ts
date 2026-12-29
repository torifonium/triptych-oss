/** collector への薄い fetch ヘルパー。同一オリジン配信が前提（dev は Vite proxy）。 */

export const TOKEN_KEY = 'triptych.apiToken';
const BASE_KEY = 'triptych.apiBase';

export function getApiBase(): string {
  return localStorage.getItem(BASE_KEY) ?? '';
}

export function setApiBase(base: string): void {
  localStorage.setItem(BASE_KEY, base);
}

export function setApiToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** サーバーが返した `{"detail": "..."}`（文字列のときだけ）。同じ 404 でも理由で出し分けるのに使う。 */
    public detail?: string,
  ) {
    super(message);
  }
}

/** collector の先（インターネット）につながらなかった時の detail（backend/dto.py と同じ文）。 */
export const UNREACHABLE = 'つながりませんでした';

export function isUnreachable(err: unknown): boolean {
  return err instanceof ApiError && err.detail === UNREACHABLE;
}

/** エラー応答の本文から FastAPI の `detail` を取り出す。JSON でない・文字列でない（422 の配列など）ときは undefined。 */
export async function readErrorDetail(res: Response): Promise<string | undefined> {
  try {
    const body: unknown = await res.json();
    const detail = (body as { detail?: unknown } | null)?.detail;
    return typeof detail === 'string' ? detail : undefined;
  } catch {
    return undefined;
  }
}

export async function apiGet<T>(path: string, params?: Record<string, string>): Promise<T> {
  const qs = params ? `?${new URLSearchParams(params)}` : '';
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(`${getApiBase()}${path}${qs}`, { headers });
  if (!res.ok) throw new ApiError(res.status, `${path}: ${res.status}`, await readErrorDetail(res));
  return (await res.json()) as T;
}

/** POST（本文があれば JSON で送る）。失敗の扱いは apiGet と同じ。 */
export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const init: RequestInit = { method: 'POST', headers };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const res = await fetch(`${getApiBase()}${path}`, init);
  if (!res.ok) throw new ApiError(res.status, `${path}: ${res.status}`, await readErrorDetail(res));
  return (await res.json()) as T;
}

async function apiSend(method: 'PUT' | 'PATCH' | 'DELETE', path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const init: RequestInit = { method, headers };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const res = await fetch(`${getApiBase()}${path}`, init);
  if (!res.ok) throw new ApiError(res.status, `${path}: ${res.status}`, await readErrorDetail(res));
  return res;
}

export async function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return (await (await apiSend('PUT', path, body)).json()) as T;
}

export async function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return (await (await apiSend('PATCH', path, body)).json()) as T;
}

/** 本文の無い応答（204）を前提にする。 */
export async function apiDelete(path: string): Promise<void> {
  await apiSend('DELETE', path);
}
