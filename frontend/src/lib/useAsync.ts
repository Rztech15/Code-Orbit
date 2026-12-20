import { useCallback, useEffect, useRef, useState } from "react";

export type AsyncState<T> =
  | { status: "loading" }
  | { status: "ready"; data: T }
  | { status: "error"; error: unknown };

/** Runs a loader when `deps` change. Late answers from an older run are ignored. */
export function useAsync<T>(loader: () => Promise<T>, deps: readonly unknown[]): [AsyncState<T>, () => void] {
  const [state, setState] = useState<AsyncState<T>>({ status: "loading" });
  const run = useRef(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  const load = useCallback(() => {
    const id = ++run.current;
    setState({ status: "loading" });
    loaderRef.current().then(
      (data) => id === run.current && setState({ status: "ready", data }),
      (error: unknown) => id === run.current && setState({ status: "error", error }),
    );
  }, []);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(load, deps);
  return [state, load];
}
