#!/usr/bin/env python3
"""PR verdi con auto-merge attivo ma rimaste fuori dalla merge queue.

GitHub a volte non accoda una PR se l'auto-merge è stato attivato prima che
i check partissero (bot che lo attivano subito dopo il push:
dependabot-automerge.yml, security-autofix.yml). Visto su ComunicaPA (#530):
PR CLEAN con check verdi, mai accodata finché l'auto-merge non è stato
disattivato e riattivato a mano.

Legge su stdin i nodi GraphQL delle PR aperte (number, isDraft,
mergeStateStatus, autoMergeRequest, mergeQueueEntry, ultimo commit
statusCheckRollup.state, timelineItems REMOVED_FROM_MERGE_QUEUE_EVENT) e
stampa JSON {"queued": [...], "requeue": [...]}.

Si rimette in coda solo chi ha l'auto-merge attivo (chi l'ha attivato vuole il
merge a check verdi; le PR in revisione manuale non lo hanno), al massimo
MAX_QUEUE_FAILURES volte dopo un'uscita dalla coda per check falliti.
Solo libreria standard.
"""
from __future__ import annotations

import json
import sys

MAX_QUEUE_FAILURES = 1


def queue_failures(pr: dict) -> int:
    nodes = ((pr.get("timelineItems") or {}).get("nodes")) or []
    # reason è una stringa libera (oggi "failed_checks"): confronto senza maiuscole.
    return sum(1 for n in nodes if str((n or {}).get("reason") or "").lower() == "failed_checks")


def rollup_state(pr: dict) -> str | None:
    nodes = ((pr.get("commits") or {}).get("nodes")) or []
    if not nodes:
        return None
    rollup = ((nodes[-1] or {}).get("commit") or {}).get("statusCheckRollup") or {}
    return rollup.get("state")


def queue_actions(prs: list[dict]) -> dict:
    eligible = [p for p in prs if p.get("autoMergeRequest") and not p.get("isDraft")]
    queued = [p["number"] for p in eligible if p.get("mergeQueueEntry")]
    requeue = [
        p["number"] for p in eligible
        if not p.get("mergeQueueEntry")
        and p.get("mergeStateStatus") == "CLEAN"
        and rollup_state(p) == "SUCCESS"
        and queue_failures(p) <= MAX_QUEUE_FAILURES
    ]
    return {"queued": sorted(queued), "requeue": sorted(requeue)}


def main() -> int:
    print(json.dumps(queue_actions(json.load(sys.stdin))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
