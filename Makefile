.PHONY: install install-editor dev eval eval-agent
install:
	cd backend && uv sync --locked
	cd frontend && pnpm install --frozen-lockfile
	$(MAKE) install-editor

install-editor:
	backend/.venv/bin/python scripts/install_editor.py

dev:
	bash scripts/dev.sh

eval:
	@cd backend && .venv/bin/python -m evals.retrieval $(EVAL_ARGS)

eval-agent:
	@cd backend && .venv/bin/python -m evals.tasks $(EVAL_ARGS)
