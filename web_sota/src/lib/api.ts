const API_BASE =
  (import.meta as unknown as { env: Record<string, string> }).env?.VITE_API_BASE_URL || "";

// The desktop window opens before its backend answers. Reads are repeated for the first 90 s,
// so a page does not stay on an error from that gap.
const STARTUP_MS = 90_000;
const loadedAt = Date.now();

async function fetchWhenUp(url: string, init?: RequestInit): Promise<Response> {
  for (;;) {
    try {
      return await fetch(url, init);
    } catch (error) {
      const isRead = (init?.method ?? "GET") === "GET";
      const starting = Date.now() - loadedAt < STARTUP_MS;
      if (!isRead || !starting || init?.signal?.aborted) throw error;
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
}

export { API_BASE, fetchWhenUp };
