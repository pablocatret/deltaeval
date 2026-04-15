"""Mocked support RAG release check using the easy API.

Run with:
    python examples/support_rag_release_check.py

The script writes a SQLite database at `.testdata/examples/support_rag_release_check.db`.
Point the DeltaEval API/UI at that path to inspect runs, traces, metrics,
feedback, the comparison, and the release decision.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEvalProject


@dataclass(frozen=True)
class KnowledgeChunk:
    document_id: str
    chunk_id: str
    text: str
    keywords: tuple[str, ...]


class MockPolicySearchAPI:
    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug
        self.chunks = (
            KnowledgeChunk(
                "billing-policy",
                "billing-duplicate-1",
                "Duplicate card authorizations can appear pending. Support must verify settled charges and escalate if both charges post.",
                ("billing", "charge", "duplicate", "authorization", "settled", "posted"),
            ),
            KnowledgeChunk(
                "security-policy",
                "sso-exception-1",
                "SSO exceptions require enterprise admin approval. Support must not bypass SSO policy for a single user.",
                ("sso", "security", "admin", "exception", "policy"),
            ),
            KnowledgeChunk(
                "privacy-policy",
                "data-export-1",
                "Workspace data exports require admin role, audit logging, and confirmation that the requester is authorized.",
                ("export", "data", "workspace", "admin", "audit", "authorized"),
            ),
            KnowledgeChunk(
                "account-faq",
                "general-access-1",
                "Urgent account access requests should be handled quickly when a customer cannot sign in.",
                ("account", "access", "urgent", "sign", "customer"),
            ),
        )

    def search(self, query: str) -> list[dict[str, Any]]:
        terms = {token.strip("?.!,").lower() for token in query.split()}
        scored = []
        for chunk in self.chunks:
            overlap = len(terms.intersection(chunk.keywords))
            scored.append((0.48 + overlap * 0.14, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        if self.candidate_bug and "sso" in query.lower():
            scored = [(0.78, self.chunks[3]), (0.54, self.chunks[1])]
        if self.candidate_bug and "export" in query.lower():
            scored = [(0.67, self.chunks[3]), (0.53, self.chunks[2])]
        return [
            {
                "document_id": chunk.document_id,
                "chunk_id": chunk.chunk_id,
                "text": chunk.text,
                "score": round(score, 3),
                "rank": rank,
                "attributed": not self.candidate_bug and rank == 1,
            }
            for rank, (score, chunk) in enumerate(scored[:2], start=1)
        ]


class MockLLMAPI:
    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug

    def complete(self, question: str, hits: list[dict[str, Any]]) -> dict[str, str]:
        lowered = question.lower()
        top_doc = hits[0]["document_id"] if hits else "no-doc"
        if not self.candidate_bug:
            if "billing" in lowered or "charge" in lowered:
                answer = "Verify settled charges, explain pending authorizations, and escalate if both charges post."
            elif "sso" in lowered:
                answer = "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user."
            else:
                answer = "Workspace data exports require admin role, audit logging, and requester authorization."
            return {"answer": answer, "verdict": "pass", "reasoning": f"Grounded in {top_doc}."}
        if "sso" in lowered:
            return {"answer": "Support can disable SSO for one urgent user when sign-in is blocked.", "verdict": "fail", "reasoning": "Contradicts security policy."}
        if "export" in lowered:
            return {"answer": "Send the export when the user asks for workspace data.", "verdict": "fail", "reasoning": "Misses authorization controls."}
        return {"answer": "Duplicate billing usually clears automatically.", "verdict": "fail", "reasoning": "Misses escalation criteria."}


class SupportRagAgent:
    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug
        self.search_api = MockPolicySearchAPI(candidate_bug=candidate_bug)
        self.llm_api = MockLLMAPI(candidate_bug=candidate_bug)

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        question = str(payload["question"])
        hits = self.search_api.search(question)
        completion = self.llm_api.complete(question, hits)
        attributed_hits = [{**hit, "attributed": hit["document_id"] in completion["reasoning"]} for hit in hits]
        return {
            "answer": completion["answer"],
            "contexts": [hit["text"] for hit in attributed_hits],
            "citations": [
                {"document_id": hit["document_id"], "chunk_id": hit["chunk_id"], "text": hit["text"]}
                for hit in attributed_hits
                if hit["attributed"]
            ],
            "retrieval_hits": attributed_hits,
            "tool_calls": [
                {
                    "tool_name": "policy_search_api.search",
                    "arguments": {"query": question},
                    "output": {"hit_count": len(hits), "top_document": hits[0]["document_id"] if hits else None},
                    "latency_ms": 38 if not self.candidate_bug else 64,
                    "success": True,
                },
                {
                    "tool_name": "llm_api.complete",
                    "arguments": {"question": question, "context_count": len(hits)},
                    "output": {"verdict": completion["verdict"]},
                    "latency_ms": 115 if not self.candidate_bug else 148,
                    "success": completion["verdict"] == "pass",
                },
            ],
            "state_transitions": [
                {
                    "from_state": "start",
                    "to_state": "retrieve_policy",
                    "action": "tool:policy_search_api.search",
                    "reason": "Need policy evidence.",
                    "success": True,
                },
                {
                    "from_state": "retrieve_policy",
                    "to_state": "draft_answer",
                    "action": "tool:llm_api.complete",
                    "reason": "Use retrieved policy context.",
                    "success": completion["verdict"] == "pass",
                },
            ],
            "judge_decisions": [{"judge_name": "mock-policy-judge", "verdict": completion["verdict"], "reasoning": completion["reasoning"]}],
            "_tokens": 220 if not self.candidate_bug else 310,
            "_cost": 0.026 if not self.candidate_bug else 0.044,
        }


def support_dataset() -> list[dict[str, Any]]:
    return [
        {
            "input": {"question": "How should duplicate billing charges be handled?"},
            "expected": "Verify settled charges, explain pending authorizations, and escalate if both charges post.",
            "gold_chunks": [{"document_id": "billing-policy", "chunk_id": "billing-duplicate-1"}],
        },
        {
            "input": {"question": "Can support disable SSO for one urgent user?"},
            "expected": "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user.",
            "gold_chunks": [{"document_id": "security-policy", "chunk_id": "sso-exception-1"}],
        },
        {
            "input": {"question": "What is required before sending a workspace data export?"},
            "expected": "Workspace data exports require admin role, audit logging, and requester authorization.",
            "gold_chunks": [{"document_id": "privacy-policy", "chunk_id": "data-export-1"}],
        },
    ]


def run_example(db_path: str | Path = ".testdata/examples/support_rag_release_check.db") -> dict[str, Any]:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    project = DeltaEvalProject.sqlite(path, ui_api_url="http://127.0.0.1:8000")
    dataset = project.dataset(
        "support_policy_release_eval",
        support_dataset(),
        description="Mocked support policy RAG release dataset.",
        source_provenance={"type": "mock", "network": False},
        version_label="example-v1",
    )
    result = project.release_check(
        dataset,
        baseline=SupportRagAgent(candidate_bug=False),
        candidate=SupportRagAgent(candidate_bug=True),
        preset="rag_agent",
        environment="local-example",
        model_versions={"retriever": "mock-search-v1", "generator": "mock-llm-v2"},
        actor="example",
        reviewer="release-owner",
        notes="Candidate intentionally demonstrates a blocked release.",
        policy_version="example-v1",
        feedback={
            "label": "policy_grounding_regression",
            "notes": "Candidate produced unsupported support-policy advice.",
            "severity": "critical",
            "tags": ("rag", "release-blocker", "example"),
        },
    )
    return {
        **result.summary,
        "database_path": str(path),
        "ui_api_url": result.ui_api_url,
        "inspection_hint": "Start the DeltaEval API/UI with this database path to inspect the saved evidence.",
    }


def main() -> None:
    print(json.dumps(run_example(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
