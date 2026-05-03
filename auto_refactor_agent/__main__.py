"""Entry point for ``python -m auto_refactor_agent``.

The module simply forwards to the ``_cli`` function defined in ``agent.py``.
This keeps the package import‑free for users who only want the CLI behaviour.
"""

from .agent import _cli

if __name__ == "__main__":
    _cli()
