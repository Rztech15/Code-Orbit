import { ButtonLink } from "../components/ui.tsx";
import { useTitle } from "../lib/router.tsx";

export function NotFound() {
  useTitle("Page not found");
  return (
    <div className="auth stack-lg">
      <h1>Page not found</h1>
      <p className="muted">The address may be mistyped, or the page has moved.</p>
      <div><ButtonLink to="/" variant="primary">Go to the home page</ButtonLink></div>
    </div>
  );
}
