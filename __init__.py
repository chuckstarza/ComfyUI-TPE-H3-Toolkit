"""ComfyUI-TPE-H3-Toolkit: CivitAI LoRA fetch, Look & Camera styles, a prompt finisher and
face refinement for wide shots, built to sit alongside the DaSiWa MiniMax H3 Director."""

WEB_DIRECTORY = "./web"

if __package__:
    from .tpe_h3.nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

    try:
        from .tpe_h3 import routes as _routes

        _routes.register()
    except Exception as _exc:  # the nodes must load even if the routes do not
        print(f"[TPE H3] button routes unavailable: {_exc}")
else:  # imported as a plain file (a test runner); ComfyUI always imports it as a package
    NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS = {}, {}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
