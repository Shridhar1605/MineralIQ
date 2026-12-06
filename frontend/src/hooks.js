import { useEffect, useRef, useState } from "react";
import { request } from "./api";

export function useResource(path, revision = 0, poll = false) {
  const [state, setState] = useState({
    data: null,
    loading: true,
    error: null,
  });
  const lastPath = useRef(path);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!path) {
      setState({ data: null, loading: false, error: null });
      return;
    }
    if (lastPath.current !== path) {
      setState({ data: null, loading: true, error: null });
      lastPath.current = path;
    }
    let active = true;
    let controller;
    const load = async () => {
      controller?.abort();
      controller = new AbortController();
      setState((s) => ({ ...s, loading: true, error: null }));
      try {
        const data = await request(path, { signal: controller.signal });
        if (active) setState({ data, loading: false, error: null });
      } catch (error) {
        if (active && error.name !== "AbortError")
          setState((s) => ({ ...s, loading: false, error }));
      }
    };
    load();
    const timer = poll ? setInterval(load, 30000) : null;
    return () => {
      active = false;
      controller?.abort();
      if (timer) clearInterval(timer);
    };
  }, [path, revision, attempt, poll]);
  return { ...state, retry: () => setAttempt((a) => a + 1) };
}

export function useLocation() {
  const [params, setParams] = useState(
    () => new URLSearchParams(location.search),
  );
  useEffect(() => {
    const update = () => setParams(new URLSearchParams(location.search));
    addEventListener("popstate", update);
    return () => removeEventListener("popstate", update);
  }, []);
  const navigate = (changes, replace = false) => {
    const next = new URLSearchParams(location.search);
    for (const [key, value] of Object.entries(changes)) {
      if (value === "" || value == null) next.delete(key);
      else next.set(key, value);
    }
    history[replace ? "replaceState" : "pushState"](
      {},
      "",
      "?" + next.toString(),
    );
    setParams(next);
  };
  return [params, navigate];
}
