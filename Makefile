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

web:
	cd web && pnpm install && pnpm build

# the whole product on the small snapshot in fixtures/, no API key needed
demo-offline: web
	VEREDICTO_SNAPSHOT=fixtures VEREDICTO_DATA=data/demo $(PY) uvicorn api.main:app --port 8000

serve: web
	$(PY) uvicorn api.main:app --port 8000

contrast:
	uv run --with gs-quant pytest engine/vendor/tests -m contrast

.PHONY: verify verify-through contrast web demo-offline serve
