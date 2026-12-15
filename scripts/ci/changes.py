#!/usr/bin/env python3
"""Merge queue di sola documentazione → i job pesanti possono saltare.

Uso in CI: python3 scripts/ci/changes.py <base> <head> → `code=true|false` su
$GITHUB_OUTPUT (stampato se non c'è). Documentazione = file sotto docs/ o con
estensione .md (nessuno è servito dalle immagini). Ogni dubbio (diff vuoto,
git che fallisce, base mancante) = code=true: si esegue tutto.

I job dipendenti usano `if: ${{ !cancelled() && needs.changes.outputs.code != 'false' }}`:
un job `changes` fallito o un output mancante fanno girare tutto. Il CI gate
conta `skipped` come verde, quindi la coda non resta ferma. Preso da
ComunicaPA/UtenzePA (scripts/ci/changes.mjs). Solo libreria standard.
"""
from __future__ import annotations

import os
import subprocess
import sys


def is_docs_only(files: list[str]) -> bool:
    if not files:
        return False
    return all(f.startswith("docs/") or f.endswith(".md") for f in files)


def changed_files(base: str, head: str) -> list[str]:
    # --no-renames: un file di codice spostato in docs/ compare anche col percorso eliminato.
    out = subprocess.run(["git", "diff", "--name-only", "--no-renames", base, head],
                         check=True, capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line]


def needs_code(base: str | None, head: str = "HEAD") -> bool:
    if not base:
        return True
    try:
        files = changed_files(base, head)
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"::warning::diff non calcolato ({e}): eseguo tutto")
        return True
    docs = is_docs_only(files)
    print(f"{len(files)} file cambiati, sola documentazione: {docs}")
    return not docs


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else None
    head = argv[2] if len(argv) > 2 else "HEAD"
    line = f"code={'true' if needs_code(base, head) else 'false'}"
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
