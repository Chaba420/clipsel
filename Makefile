PYTHON ?= python3
.PHONY: start check test
start:
	./start.sh
test:
	$(PYTHON) tools/testlauf.py
check: test
	$(PYTHON) -m compileall -q clipping tests tools
	@for f in clipping/ui/*.js; do node --check $$f || exit 1; done
	@! grep -rnE 'https?://' clipping --include=*.py --include=*.js --include=*.html --include=*.css \
	  | grep -vxE 'clipping/update\.py:[0-9]+:(API = "https://api\.github\.com/repos|SEITE = "https://github\.com)/Chaba420/clipsel/releases/latest"'
	@echo "check: alles gruen"
