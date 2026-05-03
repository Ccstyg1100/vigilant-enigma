"""Root package for the *vigilant-enigma* project.

This package simply re‑exports the ``CodeRefactorAgent`` so that users can
run the agent via ``python -m vigilant_enigma`` or import it in their own code.
"""

from .agent import CodeRefactorAgent
