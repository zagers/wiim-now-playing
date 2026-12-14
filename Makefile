VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
APP_DIR := $(HOME)/Library/Application Support/wiimart
APP_PY := $(APP_DIR)/venv/bin/python
PLIST := launchd/com.wiimart.plist
AGENT := $(HOME)/Library/LaunchAgents/com.wiimart.plist
LOG := $(HOME)/Library/Logs/wiimart.log

.PHONY: venv install test preview push run deploy install-agent uninstall-agent restart sync-env logs

venv:
	python3 -m venv $(VENV)
	$(PIP) install ".[dev]"

install: venv

test:
	$(PY) -m pytest -q

preview:
	$(PY) -m wiim_art --dry-run

push:
	$(PY) -m wiim_art --once

run:
	$(PY) -m wiim_art

# launchd cannot read ~/Documents because of macOS privacy protection, so the
# runtime lives in Application Support. The repo remains the source of truth.
deploy:
	mkdir -p "$(APP_DIR)" "$(HOME)/Library/LaunchAgents" "$(HOME)/Library/Logs"
	python3 -m venv "$(APP_DIR)/venv"
	"$(APP_DIR)/venv/bin/pip" install -q .
	cp .env "$(APP_DIR)/.env"
	chmod 600 "$(APP_DIR)/.env"
	sed "s|\$$HOME|$(HOME)|g" "$(PLIST)" > "$(AGENT)"
	launchctl bootout gui/$$(id -u)/com.zagers.wiimart 2>/dev/null || true
	launchctl bootout gui/$$(id -u)/com.wiimart 2>/dev/null || true
	launchctl bootstrap gui/$$(id -u) "$(AGENT)"
	@echo "Deployed. Logs: $(LOG)"

install-agent: deploy

uninstall-agent:
	launchctl bootout gui/$$(id -u)/com.wiimart 2>/dev/null || true
	rm -f "$(AGENT)"

restart:
	launchctl kickstart -k gui/$$(id -u)/com.wiimart

sync-env:
	cp .env "$(APP_DIR)/.env"
	chmod 600 "$(APP_DIR)/.env"
	launchctl kickstart -k gui/$$(id -u)/com.wiimart

logs:
	tail -f "$(LOG)"
