"""tivu: the single-package successor to the ``simple_module_*`` framework packages.

tivu is built to three rules, enforced by ``scripts/check_tivu_rules.py``:

* **No process-wide mutable state.** No ``global``, no module-level mutable
  containers or service instances, no ``functools.cache`` singletons. Per-app
  state lives on a :class:`tivu.core.Container`; per-request state lives on the
  one :class:`tivu.core.RequestContext`.
* **Explicit wiring.** The host lists its modules in an
  :class:`tivu.core.AppComposition` and passes it to
  :func:`tivu.hosting.create_app`. Nothing is discovered through entry points.
* **Strict boundary.** tivu never imports a ``simple_module_*`` package or a
  feature module. Code outside a tivu subpackage imports only its public facade
  (``tivu.core``, ``tivu.hosting``), never an underscored module.

The old ``simple_module_*`` packages stay in place while code moves here.
"""
