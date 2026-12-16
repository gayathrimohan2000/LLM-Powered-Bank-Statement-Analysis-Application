"""Import every module and build the OpenAPI document (catches wiring errors)."""
import importlib
import pkgutil

import app

for m in pkgutil.walk_packages(app.__path__, "app."):
    importlib.import_module(m.name)

from app.main import app as fastapi_app  # noqa: E402

spec = fastapi_app.openapi()
print(f"OK: {len(spec['paths'])} API paths")
