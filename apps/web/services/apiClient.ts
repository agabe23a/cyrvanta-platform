/**
 * Typed HTTP client scaffold for the CYRVANTA FastAPI backend (/api/v1).
 * Never embeds broker credentials or secret tokens in client bundles.
 */

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  trading_environment: "demo" | "live";
  timestamp: string;
}

export class CyrvantaApiClient {
  private readonly baseUrl: string;

  constructor(baseUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  async getHealth(): Promise<HealthResponse> {
    const res = await fetch(`${this.baseUrl}/health`, { cache: "no-store" });
    if (!res.ok) {
      throw new Error(`Health check failed with status ${res.status}`);
    }
    return res.json() as Promise<HealthResponse>;
  }

  async request<T>(
    path: string,
    options: RequestInit & { accessToken?: string } = {},
  ): Promise<T> {
    const { accessToken, headers, ...rest } = options;
    const res = await fetch(`${this.baseUrl}${path}`, {
      ...rest,
      headers: {
        "Content-Type": "application/json",
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...(headers ?? {}),
      },
      cache: "no-store",
    });

    if (!res.ok) {
      const text = await res.text();
      throw new Error(`CYRVANTA API error (${res.status}): ${text}`);
    }
    return res.json() as Promise<T>;
  }
}
