# make verify H=3         run the automatic checks of milestone 3
# make verify-through H=5 run milestones 1..5 (nothing breaks backwards)
# Live API checks are skipped unless COINGECKO_API_KEY is set.
H ?= 1
PY = uv run

verify:
	@mkdir -p docs/verification
	@$(PY) python scripts/verify.py $(H)

verify-through:
	@mkdir -p docs/verification
	@$(PY) python scripts/verify.py --through $(H)

contrast:
	uv run --with gs-quant pytest engine/vendor/tests -m contrast

.PHONY: verify verify-through contrast
