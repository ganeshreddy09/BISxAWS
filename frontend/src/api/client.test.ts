import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("BIS Nexus API client", () => {
  it("uses the configured dashboard route and returns the response envelope", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: { counts: { manufacturers: 5 } }, warnings: ["Synthetic demo"] }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const response = await api.dashboard();

    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/api\/v1\/dashboard$/), expect.objectContaining({ headers: { Accept: "application/json" } }));
    expect(response.data.counts.manufacturers).toBe(5);
    expect(response.warnings).toContain("Synthetic demo");
  });

  it("sends manufacturer search as an encoded query string", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: [], warnings: [], meta: { page: 1, page_size: 100, total: 0, pages: 0 } }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await api.manufacturers("Apex Demo");

    expect(String(fetchMock.mock.calls[0][0])).toContain("/api/v1/manufacturers?q=Apex+Demo&page_size=100");
  });

  it("uploads bulk CSV through the contract field named file", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: { results: [] }, warnings: [] }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["identifier\nCM/L-1000001"], "sample.csv", { type: "text/csv" });

    await api.bulkVerify(file);

    const request = fetchMock.mock.calls[0][1] as RequestInit;
    expect((request.body as FormData).get("file")).toBe(file);
    expect(request.headers).toEqual({ Accept: "application/json" });
  });

  it("uses file_a and file_b for document comparison uploads", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: {}, warnings: [] }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const fileA = new File(["Clause A"], "edition-a.txt", { type: "text/plain" });
    const fileB = new File(["Clause B"], "edition-b.txt", { type: "text/plain" });

    await api.compareStandardFiles(fileA, fileB, true);

    const form = fetchMock.mock.calls[0][1]?.body as FormData;
    expect(form.get("file_a")).toBe(fileA);
    expect(form.get("file_b")).toBe(fileB);
    expect(form.get("explain_implications")).toBe("true");
  });

  it("surfaces the backend error envelope without losing its status or code", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: "INVALID_FILE", message: "Upload a .csv file.", details: [] } }), { status: 415 })));

    await expect(api.certifications()).rejects.toMatchObject({ name: "ApiError", status: 415, code: "INVALID_FILE", message: "Upload a .csv file." });
  });

  it("turns a network failure into an actionable local API message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));

    await expect(api.health()).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });
  });
});
