import { useEffect, useState } from 'react';
import { fetchApi } from './api';

type Result<T> = { state: 'loading' } | { state: 'success'; data: T } | { state: 'error'; message: string };

export function useApi<T>(path: string) {
  const [result, setResult] = useState<Result<T>>({ state: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setResult({ state: 'loading' });
    fetchApi<T>(path, controller.signal)
      .then(data => { if (!controller.signal.aborted) setResult({ state: 'success', data }); })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setResult({
          state: 'error', message: error instanceof Error ? error.message : 'An unexpected error occurred.',
        });
      });
    return () => controller.abort();
  }, [path, attempt]);
  return { result, retry: () => setAttempt(value => value + 1) };
}
