# Privacy And Data Responsibility

DeltaEval is self-hosted software. The authors and contributors do not operate a hosted DeltaEval service through this repository, do not receive data from user deployments, and do not determine why or how operators process data in their own deployments.

Operators are responsible for the data they ingest, store, evaluate, export, transmit, or send to third-party systems through DeltaEval. This includes prompts, outputs, traces, spans, retrieval chunks, tool-call arguments and outputs, user identifiers, feedback, logs, datasets, scorecards, and release decisions.

Before using DeltaEval with personal data, confidential data, regulated data, production traces, secrets, customer content, employee data, or security-sensitive material, operators should define and verify their own:

- Legal basis, retention policy, deletion process, and access controls.
- Data minimization and redaction rules for traces, prompts, contexts, tool calls, logs, and artifacts.
- Backup, export, audit, and incident-response procedures.
- Provider review for external LLM judges, model gateways, storage backends, observability pipelines, and any other third-party service.
- Internal approval process for regulated, high-risk, employment, healthcare, financial, safety, security, or rights-affecting use cases.

DeltaEval can store sensitive evidence by design. The project does not guarantee that stored data is anonymized, pseudonymized, free of secrets, free of personal data, suitable for cross-border transfer, suitable for regulated processing, or safe to share with model providers. Operators must decide what data may enter the system and which users, services, and providers may access it.

Optional external LLM judging can send evaluation inputs, outputs, context, and rubric material to the configured provider or gateway. Keep `DELTAEVAL_LLM_JUDGE_ENABLED=false` unless the operator has reviewed the endpoint, provider terms, data-processing obligations, logging behavior, retention behavior, and security controls.

Release decisions, scores, failure classifications, and judge outputs are decision-support artifacts. They should not be used as the sole basis for automated decisions affecting people, legal rights, employment, credit, healthcare, safety, security, or access to services. Operators are responsible for human review, oversight, documentation, and compliance obligations that apply to their use case.

This document is not legal advice. See `DISCLAIMER.md` and `LICENSE`.
