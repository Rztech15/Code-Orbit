"""Every route must require sign-in unless it is on the reviewed public list below.

This reads the source files, so it runs without FastAPI. If you add a route and this test fails,
either protect it or, if it really is public, add it to PUBLIC after thinking about what it exposes.
"""

import ast
import pathlib

API_DIR = pathlib.Path(__file__).resolve().parents[1] / "app" / "api"
METHODS = {"get", "post", "put", "patch", "delete"}
AUTH_DEPENDENCIES = {"get_current_user", "require_admin", "require_staff", "staff_ctx", "admin_ctx", "require_roles"}

# Reviewed public routes: (METHOD, path). Each answer must be safe for anyone on the internet.
PUBLIC = {
    ("POST", "/auth/register"),            # rate limited
    ("POST", "/auth/verify-email"),        # needs a secret token; rate limited
    ("POST", "/auth/login"),               # rate limited three ways
    ("POST", "/auth/refresh"),             # needs the refresh cookie; rate limited
    ("POST", "/auth/logout"),              # revokes the session named by the refresh cookie, if any
    ("POST", "/auth/forgot-password"),     # always 202; rate limited
    ("POST", "/auth/reset-password"),      # needs a secret token; rate limited
    ("GET", "/learning-paths"),            # public catalog: published paths only
    ("GET", "/courses"),                   # public catalog: published courses, paged, no lesson content
    ("GET", "/courses/{slug}"),            # public catalog: outline of published lessons, no lesson content
    ("GET", "/plans"),                     # prices are shown before sign-up
    ("GET", "/certificates/verify/{code}"),  # holder name and course only; rate limited
}


def _prefixes(tree: ast.Module) -> dict[str, str]:
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") == "APIRouter":
            prefix = next((k.value.value for k in node.value.keywords if k.arg == "prefix"), "")
            for target in node.targets:
                found[target.id] = prefix
    return found


def _uses_auth(func: ast.FunctionDef) -> bool:
    defaults = [*func.args.defaults, *[d for d in func.args.kw_defaults if d is not None]]
    for d in defaults:
        if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends" and d.args:
            target = d.args[0]
            if isinstance(target, ast.Name) and target.id in AUTH_DEPENDENCIES:
                return True
            if isinstance(target, ast.Call) and getattr(target.func, "id", "") in AUTH_DEPENDENCIES:
                return True
    return False


def collect_routes():
    routes = []
    for path in sorted(API_DIR.glob("*.py")):
        if path.name in ("deps.py", "router.py", "__init__.py"):
            continue
        tree = ast.parse(path.read_text())
        prefixes = _prefixes(tree)
        for func in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            for dec in func.decorator_list:
                if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in METHODS
                        and isinstance(dec.func.value, ast.Name) and dec.func.value.id in prefixes):
                    route = prefixes[dec.func.value.id] + dec.args[0].value
                    routes.append((dec.func.attr.upper(), route, path.name, func.name, _uses_auth(func)))
    return routes


def test_the_scanner_finds_the_routes():
    routes = collect_routes()
    assert len(routes) > 100
    assert ("POST", "/auth/login") in {(m, p) for m, p, *_ in routes}


def test_every_unprotected_route_is_on_the_reviewed_public_list():
    open_routes = {(m, p) for m, p, _, _, protected in collect_routes() if not protected}
    unexpected = open_routes - PUBLIC
    assert not unexpected, f"Routes without a sign-in requirement: {sorted(unexpected)}"


def test_the_public_list_has_no_stale_entries():
    open_routes = {(m, p) for m, p, _, _, protected in collect_routes() if not protected}
    assert PUBLIC <= open_routes, f"Listed as public but not found or protected: {sorted(PUBLIC - open_routes)}"


def test_admin_routes_use_an_admin_or_staff_dependency():
    for method, route, file, name, _protected in collect_routes():
        if route.startswith("/admin"):
            source = (API_DIR / file).read_text()
            func = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == name)
            deps = {d.args[0].id for d in [*func.args.defaults] if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends"
                    and d.args and isinstance(d.args[0], ast.Name)}
            assert deps & {"require_admin", "require_staff", "staff_ctx", "admin_ctx"}, f"{method} {route} is under /admin without an admin dependency"
