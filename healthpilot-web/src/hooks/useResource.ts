import { useCallback, useEffect, useState } from 'react';
import { isCanceled, toApiError } from '../api/client';
import type { ApiError } from '../api/client';

export function useResource<T>(loader: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<{
    data?: T;
    error?: ApiError;
    loader: typeof loader;
    revision: number;
  }>();
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    loader(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, loader, revision });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted && !isCanceled(error))
          setState({ error: toApiError(error), loader, revision });
      });
    return () => controller.abort();
  }, [loader, revision]);
  // A result belongs to one exact query. Never flash the previous query's data.
  const current =
    state?.loader === loader && state.revision === revision ? state : undefined;
  return {
    data: current?.data,
    error: current?.error,
    loading: !current,
    reload,
  };
}
