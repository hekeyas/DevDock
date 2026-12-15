.PHONY: install install-editor dev doctor setup verify stop eval eval-agent
install:
	cd backend && uv sync --locked
	@cd frontend && test "pnpm@$$(pnpm --version)" = "$$(node -p 'require("./package.json").packageManager')" || \
		{ echo "请使用 frontend/package.json 锁定的 pnpm 版本。"; exit 1; }
	cd frontend && pnpm install --frozen-lockfile
ifndef DEVDOCK_CODE_SERVER
	$(MAKE) install-editor
endif

install-editor:
	backend/.venv/bin/python scripts/install_editor.py

dev:
	bash scripts/dev.sh

doctor setup verify stop:
	@python3 scripts/setup.py $@

eval:
	@cd backend && .venv/bin/python -m evals.retrieval $(EVAL_ARGS)

eval-agent:
	@cd backend && .venv/bin/python -m evals.tasks $(EVAL_ARGS)
