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

# the whole product on the small snapshot in fixtures/: no API key, no wallet, no network (the freeze is kept in a local file)
demo-offline: web
	VEREDICTO_SNAPSHOT=fixtures VEREDICTO_DATA=data/demo SOLANA_CLUSTER=offline $(PY) uvicorn api.main:app --port 8000

serve: web
	$(PY) uvicorn api.main:app --port 8000

# what a judge does on a clean machine: clone, demo-offline, the flow up to the verdict with a stopwatch (needs Docker)
clean-run:
	sh scripts/clean_run.sh

# what people did on the hosted service: calls per action and what they typed (DAYS=30 for a longer window)
events:
	@uv run --env-file .env.vercel.local python -m scripts.events $(DAYS)

# who signed in on the hosted service, with their studies and verdicts
users:
	@uv run --env-file .env.vercel.local python -m scripts.users

# the biggest pools of today with each pool's real fee -> data/majors/snapshots/majors (about 460 Coingecko calls).
# Serve it with VEREDICTO_SNAPSHOT=data/majors/snapshots/majors. Delete data/majors first to refresh the candles.
majors:
	$(PY) python -m engine.majors

contrast:
	uv run --with gs-quant pytest engine/vendor/tests -m contrast

.PHONY: majors verify verify-through contrast web demo-offline serve clean-run
