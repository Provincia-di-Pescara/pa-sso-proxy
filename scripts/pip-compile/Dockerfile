# Immagine Python 3.12 usata SOLO da scripts/compile-requirements.sh per i lock
# satosa (venv 3.12 dell'immagine iam-proxy-italia). Non viene costruita:
# lo script legge tag+digest da questa riga FROM. Digest fisso, aggiornato da
# dependabot (stessa minor: il cambio 3.12 → 3.13 va fatto insieme a upstream).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
# Non costruita (vedi sopra): USER solo per coerenza con la regola Trivy DS-0002.
USER 65534
