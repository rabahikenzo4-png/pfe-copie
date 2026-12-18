"""Noms des cookies d'authentification (docs/contrats/jeton.md, 3)."""

COOKIE_ACCES = "sga_acces"  # jeton d'accès, 15 minutes, Path=/
COOKIE_SESSION = "sga_session"  # jeton de rafraîchissement opaque, 8 heures, Path=/auth
