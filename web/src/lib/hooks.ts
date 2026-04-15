import { useEffect, useRef, useState } from "react";

export function useAsyncData<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: unknown[] = [],
  options?: { keepPreviousData?: boolean }
) {
  const keepPreviousData = options?.keepPreviousData ?? true;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    const controller = new AbortController();
    const hasData = data !== null;
    if (!keepPreviousData || !hasData) {
      setLoading(true);
    } else {
      setRefreshing(true);
    }
    setError(null);
    loader(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted && requestIdRef.current === requestId) {
          setData(result);
        }
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted && requestIdRef.current === requestId) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted && requestIdRef.current === requestId) {
          setLoading(false);
          setRefreshing(false);
        }
      });
    return () => {
      controller.abort();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, reloadKey]);

  return {
    data,
    error,
    loading,
    refreshing,
    reload: () => setReloadKey((value) => value + 1),
    setData
  };
}

type MutationState = {
  loading: boolean;
  error: string | null;
  success: boolean;
};

export function useMutation<TArgs, TResult>(action: (args: TArgs) => Promise<TResult>) {
  const [state, setState] = useState<MutationState>({
    loading: false,
    error: null,
    success: false
  });

  async function mutate(args: TArgs) {
    setState({ loading: true, error: null, success: false });
    try {
      const result = await action(args);
      setState({ loading: false, error: null, success: true });
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unknown error";
      setState({ loading: false, error: message, success: false });
      throw error;
    }
  }

  function reset() {
    setState({ loading: false, error: null, success: false });
  }

  return {
    ...state,
    mutate,
    reset
  };
}
