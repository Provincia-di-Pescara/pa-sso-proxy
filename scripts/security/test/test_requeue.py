"""Test di requeue.py su nodi GraphQL fissi (mai PR vive)."""
from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import requeue  # noqa: E402


def pr(number, *, auto=True, queued=False, state="CLEAN", rollup="SUCCESS", failures=0, draft=False):
    return {
        "number": number,
        "isDraft": draft,
        "mergeStateStatus": state,
        "autoMergeRequest": {"enabledAt": "2026-12-15T00:00:00Z"} if auto else None,
        "mergeQueueEntry": {"state": "QUEUED"} if queued else None,
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": rollup} if rollup else None}}]},
        "timelineItems": {"nodes": [{"reason": "failed_checks"}] * failures},
    }


class QueueActionsTests(unittest.TestCase):
    def test_green_out_of_queue_is_requeued(self):
        self.assertEqual(requeue.queue_actions([pr(1)]), {"queued": [], "requeue": [1]})

    def test_already_queued(self):
        self.assertEqual(requeue.queue_actions([pr(2, queued=True)]), {"queued": [2], "requeue": []})

    def test_without_auto_merge_never_touched(self):
        # PR in revisione manuale (major, librerie SPID/CIE): mai accodate da qui.
        self.assertEqual(requeue.queue_actions([pr(3, auto=False), pr(4, auto=False, queued=True)]),
                         {"queued": [], "requeue": []})

    def test_not_green_or_not_clean(self):
        prs = [pr(5, rollup="PENDING"), pr(6, rollup="FAILURE"), pr(7, state="BEHIND"),
               pr(8, state="BLOCKED"), pr(9, rollup=None), pr(10, draft=True)]
        self.assertEqual(requeue.queue_actions(prs)["requeue"], [])

    def test_failure_limit(self):
        self.assertEqual(requeue.queue_actions([pr(11, failures=1)])["requeue"], [11])
        self.assertEqual(requeue.queue_actions([pr(12, failures=2)])["requeue"], [])

    def test_reason_case_insensitive_and_missing_fields(self):
        p = pr(13)
        p["timelineItems"] = {"nodes": [{"reason": "FAILED_CHECKS"}, {"reason": "FAILED_CHECKS"}, None]}
        self.assertEqual(requeue.queue_actions([p])["requeue"], [])
        bare = {"number": 14, "autoMergeRequest": {}, "mergeStateStatus": "CLEAN"}
        self.assertEqual(requeue.queue_actions([bare]), {"queued": [], "requeue": []})


if __name__ == "__main__":
    unittest.main()
