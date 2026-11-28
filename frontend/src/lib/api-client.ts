export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface DetailedHealthResponse {
  data: {
    status: "ok" | "degraded";
    database: {
      status: "ok" | "unreachable";
      name?: string;
      version?: string;
    };
  };
  meta: {
    timestamp: string;
  };
}

export async function fetchDetailedHealth(): Promise<DetailedHealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/health/detailed`, {
    method: "GET",
    credentials: "include",
    cache: "no-store",
  });
  return (await response.json()) as DetailedHealthResponse;
}
