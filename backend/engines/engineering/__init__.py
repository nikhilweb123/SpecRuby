"""Deterministic engineering rules: feasibility, process planning, tool/gauge requirements, quality plans, VA/VE.

Pure functions (no FastAPI/SQLAlchemy). They only read values an engineer has confirmed or entered, never invent
dimensions, tolerances, materials or times, and return their assumptions and risks next to each result.
"""
