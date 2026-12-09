import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "./format";

/** 주소의 # 뒤를 화면 경로로 씀: "#/alarms/abc" → ["alarms", "abc"] */
export function useRoute(): string[] {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const onChange = () => setParts(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return parts;
}

export function go(...parts: string[]): void {
  window.location.hash = "/" + parts.map(encodeURIComponent).join("/");
}

export function href(...parts: string[]): string {
  return "#/" + parts.map(encodeURIComponent).join("/");
}

export interface Loaded<T> { data: T | null; error: string | null; loading: boolean; reload: () => void }

/**
 * 값을 불러오고, intervalMs가 0보다 크면 그 주기로 다시 불러옴.
 * 탭이 가려져 있을 때는 서버에 묻지 않습니다. deps가 바뀌면 처음부터 다시 불러옵니다.
 */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[], intervalMs = 0): Loaded<T> {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: true });
  const [turn, setTurn] = useState(0);
  const loader = useRef(load);
  loader.current = load;
  const loaded = useRef(false);

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setState((old) => (old.loading ? old : { ...old, loading: true }));
    const run = async () => {
      if (!document.hidden || !loaded.current) {
        try {
          const data = await loader.current();
          loaded.current = true;
          if (alive) setState({ data, error: null, loading: false });
        } catch (error) {
          if (alive) setState((old) => ({ data: old.data, error: errorText(error), loading: false }));
        }
      }
      if (alive && intervalMs > 0) timer = setTimeout(run, intervalMs);
    };
    run();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, intervalMs, turn]);

  const reload = useCallback(() => setTurn((n) => n + 1), []);
  return { ...state, reload };
}

/** 값이 잠잠해진 뒤에만 반영 (슬라이더를 움직이는 동안 서버에 계속 묻지 않게) */
export function useDebounced<T>(value: T, delayMs = 300): T {
  const [settled, setSettled] = useState(value);
  const key = JSON.stringify(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delayMs);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, delayMs]);
  return settled;
}

/** 저장, 분석처럼 누르면 한 번 실행되는 동작의 진행 상태 */
export function useAction<A extends unknown[]>(action: (...args: A) => Promise<unknown>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const run = async (doneText: string | null, ...args: A) => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await action(...args);
      setDone(doneText);
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, done, run };
}
