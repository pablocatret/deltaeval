## Summary

Describe the change and the user/developer workflow it improves.

## Domain

Choose the primary domain:

- [ ] Spec
- [ ] Execution
- [ ] Evaluation
- [ ] Observability
- [ ] Registry
- [ ] Access/API
- [ ] UI Control Room
- [ ] Documentation/tooling

## Contract And Persistence Impact

- Public API/schema changes:
- Migration or rehydration impact:
- Backward compatibility notes:

## Verification

- [ ] `make release-check`
- [ ] `cd web && npm test`
- [ ] `cd web && npm run build`
- [ ] `.venv/bin/python scripts/run_product_e2e.py`
- [ ] `python scripts/check_repo_hygiene.py --include-untracked`

## Notes For Review

Call out risks, tradeoffs, or follow-up work.
