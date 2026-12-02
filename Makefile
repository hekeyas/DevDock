.PHONY: install install-editor dev
install:
	cd backend && uv sync --locked
	cd frontend && pnpm install --frozen-lockfile
	$(MAKE) install-editor

install-editor:
	backend/.venv/bin/python scripts/install_editor.py

dev:
	bash scripts/dev.sh
