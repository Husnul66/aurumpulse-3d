const apiOrigin = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000")
  .replace(/\/+$/, "");
export const API_BASE_URL = apiOrigin.endsWith("/api")
  ? apiOrigin
  : `${apiOrigin}/api`;

export type MarketPrice = {
  symbol: string;
  price: number;
  change_24h: number;
  high_24h: number;
  low_24h: number;
  volume_24h: number;
  cache_status: "HIT" | "MISS";
  latency_ms: number;
};

export type MarketNews = {
  symbol: string;
  title: string;
  text: string;
  source: string;
};

export type Alert = {
  id: number;
  symbol: string;
  min_price: number;
  max_price: number;
  email: string;
  is_active: boolean;
  last_triggered_at: string | null;
  created_at: string;
};

export type TriggerLog = {
  id: number;
  alert_id: number;
  triggered_price: number;
  direction: "ABOVE" | "BELOW";
  ai_summary_json: string;
  screenshot_path: string | null;
  created_at: string;
};

export type MarketHistory = {
  symbol: string;
  price: number;
  change_24h: number;
  recorded_at: string;
};

export type Telemetry = {
  visited_nodes: string[];
  agent_flows: Record<string, string[]>;
  daily_records: number;
  cache: {
    hits: number;
    misses: number;
    size: number;
  };
};

export type MonitoringResult = {
  recorded_count: number;
  recorded_symbols: string[];
  triggered_alerts: Array<{
    alert_id: number;
    symbol: string;
    direction: "ABOVE" | "BELOW";
    email_sent: boolean;
  }>;
  failed_alerts: Array<{ alert_id: number; reason: string }>;
  agent_flows: Record<string, string[]>;
};

async function responseError(response: Response): Promise<Error> {
  let detail = `İstek başarısız oldu (${response.status})`;
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      const value = body.detail;
      detail = typeof value === "string" ? value : JSON.stringify(value);
    }
  } catch {
    // Keep the HTTP status when the server does not return JSON.
  }
  return new Error(detail);
}

export async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}/${path}`, init);
  if (!response.ok) {
    throw await responseError(response);
  }
  return (await response.json()) as T;
}

export async function requestNoContent(
  path: string,
  init?: RequestInit,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/${path}`, init);
  if (!response.ok) {
    throw await responseError(response);
  }
}
