import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type AnchorHTMLAttributes,
  type MouseEvent,
  type ReactNode,
} from "react";

import { matchRoute, type Params } from "./route-match.ts";

interface Location {
  path: string;
  search: string;
}

interface RouterValue {
  location: Location;
  navigate: (to: string, options?: { replace?: boolean }) => void;
}

const RouterContext = createContext<RouterValue | null>(null);

function current(): Location {
  return { path: window.location.pathname, search: window.location.search };
}

export function RouterProvider({ children }: { children: ReactNode }) {
  const [location, setLocation] = useState<Location>(current);

  useEffect(() => {
    const onPop = () => setLocation(current());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((to: string, options?: { replace?: boolean }) => {
    if (options?.replace) window.history.replaceState(null, "", to);
    else window.history.pushState(null, "", to);
    setLocation(current());
    window.scrollTo(0, 0);
    // Move keyboard and screen-reader focus to the new page, like a real page load would.
    requestAnimationFrame(() => document.getElementById("main")?.focus());
  }, []);

  const value = useMemo(() => ({ location, navigate }), [location, navigate]);
  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
}

function useRouter(): RouterValue {
  const value = useContext(RouterContext);
  if (!value) throw new Error("Router is missing");
  return value;
}

export const useNavigate = () => useRouter().navigate;
export const useLocation = () => useRouter().location;

export function useSearchParams(): [URLSearchParams, (next: Record<string, string | null>) => void] {
  const { location, navigate } = useRouter();
  const params = useMemo(() => new URLSearchParams(location.search), [location.search]);
  const update = useCallback(
    (next: Record<string, string | null>) => {
      const merged = new URLSearchParams(location.search);
      for (const [key, value] of Object.entries(next)) {
        if (value === null || value === "") merged.delete(key);
        else merged.set(key, value);
      }
      const query = merged.toString();
      navigate(`${location.path}${query ? `?${query}` : ""}`, { replace: true });
    },
    [location.path, location.search, navigate],
  );
  return [params, update];
}

type LinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> & { to: string };

export function Link({ to, onClick, children, ...rest }: LinkProps) {
  const navigate = useNavigate();
  const handle = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    const plain = event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    if (event.defaultPrevented || !plain || rest.target === "_blank") return;
    event.preventDefault();
    navigate(to);
  };
  return (
    <a href={to} onClick={handle} {...rest}>
      {children}
    </a>
  );
}

export interface RouteDef {
  path: string;
  render: (params: Params) => ReactNode;
}

export function Routes({ routes, notFound }: { routes: RouteDef[]; notFound: ReactNode }) {
  const { location } = useRouter();
  for (const route of routes) {
    const params = matchRoute(route.path, location.path);
    if (params) return <>{route.render(params)}</>;
  }
  return <>{notFound}</>;
}

/** Sets the browser tab title for the page. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · CodeOrbit` : "CodeOrbit";
  }, [title]);
}
