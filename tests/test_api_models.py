from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval.api.models import FeedbackRequest, RunSubmissionRequest, TaskSpecInputModel, ValidationError


class ApiModelTests(unittest.TestCase):
    def test_run_submission_requires_runtime_name(self) -> None:
        with self.assertRaises(ValidationError):
            RunSubmissionRequest(
                name="run",
                dataset_name="dataset",
                task=TaskSpecInputModel(name="qa"),
                evaluator_names=["exact_match"],
            )

    def test_feedback_request_accepts_structured_payload(self) -> None:
        request = FeedbackRequest(run_id="run_1", label="approved", tags=["gold"])
        self.assertEqual(request.run_id, "run_1")
        self.assertEqual(request.tags, ["gold"])


if __name__ == "__main__":
    unittest.main()
