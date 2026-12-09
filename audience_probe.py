"""Службове: як виглядає «👥 Аудиторія» (лише друкує)."""
import os
import ga4
fmt = lambda n: f"{int(n):,}".replace(",", " ")  # noqa: E731
print("\n".join(ga4.audience_section(int(os.getenv("DAYS") or 30), fmt)))
