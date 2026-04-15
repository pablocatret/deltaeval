import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAsyncData } from "./hooks";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useAsyncData", () => {
  it("retains previous data while refreshing", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const loader = vi
      .fn<(signal: AbortSignal) => Promise<string>>()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise);

    const { result, rerender } = renderHook(({ query }) => useAsyncData(loader, [query]), {
      initialProps: { query: "first" }
    });

    act(() => {
      first.resolve("alpha");
    });

    await waitFor(() => {
      expect(result.current.data).toBe("alpha");
      expect(result.current.loading).toBe(false);
    });

    rerender({ query: "second" });
    expect(result.current.data).toBe("alpha");
    expect(result.current.refreshing).toBe(true);

    act(() => {
      second.resolve("beta");
    });

    await waitFor(() => {
      expect(result.current.data).toBe("beta");
      expect(result.current.refreshing).toBe(false);
    });
  });

  it("ignores aborted and out-of-order responses", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const loader = vi
      .fn<(signal: AbortSignal) => Promise<string>>()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise);

    const { result, rerender } = renderHook(({ query }) => useAsyncData(loader, [query]), {
      initialProps: { query: "first" }
    });

    rerender({ query: "second" });

    act(() => {
      first.resolve("stale");
      second.resolve("fresh");
    });

    await waitFor(() => {
      expect(result.current.data).toBe("fresh");
      expect(result.current.error).toBeNull();
    });
  });
});
