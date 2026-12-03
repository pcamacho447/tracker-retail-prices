.PHONY: verify verify-rust verify-py gate release daily daily-dry-run install-timer tablas subido historial kpis kpis-backfill tercera-revision fichas fichas-dry-run identidad-migrate identidad identidad-dry-run identidad-backup identidad-verify-recovery identidad-candidatos revisar-cola auditar-conflictos equivalentes analisis reporte-semanal demo ml-setup ml-train ml-eval verify-ml

PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

verify: verify-rust verify-py

verify-rust:
	cd rust-ingestor && cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked

verify-py:
	.venv/bin/pytest -q

gate:
	.venv/bin/python scripts/inspect_bronze.py --bronze-dir data/bronze --gate

release:
	cd rust-ingestor && cargo build --release --locked

daily:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python scripts/daily_run.py

daily-dry-run:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python scripts/daily_run.py --dry-run

install-timer:
	install -D -m644 ops/systemd/retail-intel-daily.service $(HOME)/.config/systemd/user/retail-intel-daily.service
	install -D -m644 ops/systemd/retail-intel-daily.timer $(HOME)/.config/systemd/user/retail-intel-daily.timer
	install -D -m644 ops/systemd/retail-intel-weekly.service $(HOME)/.config/systemd/user/retail-intel-weekly.service
	install -D -m644 ops/systemd/retail-intel-weekly.timer $(HOME)/.config/systemd/user/retail-intel-weekly.timer
	systemctl --user daemon-reload

tablas:
	.venv/bin/python scripts/tables.py build --dt $(DT)

subido:
	.venv/bin/python scripts/tables.py subido $(PERIODO)

historial:
	.venv/bin/python scripts/historial.py

DAYS ?= 7

kpis:
	.venv/bin/python scripts/kpis.py show --days $(DAYS)

kpis-backfill:
	.venv/bin/python scripts/kpis.py backfill

referencia-muestra:
	.venv/bin/python -m scripts.referencia.muestreo --dt $(DT)

etiquetar-pares:
	.venv/bin/python -m scripts.referencia.etiquetar pares

revisar-pares:
	.venv/bin/python -m scripts.referencia.etiquetar pares --revision

tercera-revision:
	.venv/bin/python -m scripts.referencia.etiquetar pares --tercera

adjudicar-pares:
	.venv/bin/python -m scripts.referencia.etiquetar pares --adjudicar

etiquetar-nombres:
	.venv/bin/python -m scripts.referencia.etiquetar nombres

MOTOR ?= v0

referencia-metricas:
	.venv/bin/python -m scripts.referencia.evaluar --division $(DIV) --motor $(MOTOR) --motivo "$(MOTIVO)"

referencia-piloto:
	.venv/bin/python -m scripts.referencia.evaluar --piloto --ronda 3

referencia-rendimiento:
	.venv/bin/python -m scripts.referencia.evaluar --rendimiento --dt $(DT)

referencia-verificar:
	.venv/bin/python -m scripts.referencia.evaluar --verificar

fichas:
	.venv/bin/python -m scripts.matching.fichas

fichas-dry-run:
	.venv/bin/python -m scripts.matching.fichas --dry-run

identidad-migrate:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.identidad --migrate-only

identidad:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.identidad

identidad-dry-run:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.identidad --dry-run

identidad-backup:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.identidad --backup

identidad-verify-recovery:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.verify_recovery

MAX_PENDING ?= 500

identidad-candidatos:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.probabilistico --retailer $(if $(RETAILER),$(RETAILER),all) --max-pending $(MAX_PENDING)

RETAILER ?=
REASON ?=

revisar-cola:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.revisar $(if $(RETAILER),--retailer $(RETAILER)) $(if $(REASON),--reason $(REASON))

auditar-conflictos:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.auditar_conflictos $(if $(RETAILER),--retailer $(RETAILER))

equivalentes:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.equivalentes

VENV_ANALISIS ?= $(HOME)/.local/share/venvs/retail-analisis

analisis:
	@if [ ! -d "$(VENV_ANALISIS)" ]; then \
		uv venv --python 3.12 $(VENV_ANALISIS); \
		uv pip install --python $(VENV_ANALISIS)/bin/python -r analisis/requirements.txt; \
	fi
	$(VENV_ANALISIS)/bin/python analisis/construir_notebook.py
	$(VENV_ANALISIS)/bin/python analisis/auditar_cifras.py

reporte-semanal:
	.venv/bin/python scripts/reporte_semanal.py

demo:
	$(PYTHON) scripts/demo.py

VENV_ML ?= $(HOME)/.local/share/venvs/retail-ml

ml-setup:
	@if [ ! -d "$(VENV_ML)" ]; then \
		uv venv --python 3.12 $(VENV_ML); \
	fi
	uv pip install --python $(VENV_ML)/bin/python -r ml/requirements.txt

ml-train:
	$(VENV_ML)/bin/python -m scripts.ml.train_matcher --fixtures tests/fixtures/matching --models-dir models --docs-dir docs/referencia --seed 42

ml-eval:
	$(VENV_ML)/bin/python -m scripts.ml.train_matcher --fixtures tests/fixtures/matching --models-dir models --docs-dir docs/referencia --seed 42 --eval-only

verify-ml:
	$(VENV_ML)/bin/pytest -m ml -q tests/test_ml_pipeline.py








VENV_ML ?= $(HOME)/.local/share/venvs/retail-ml

.PHONY: price-drop-train price-drop-eval verify-price-drop-ml price-drop-notebook

price-drop-train:
	$(VENV_ML)/bin/python -m scripts.ml.price_drop.train --models-dir models/price_drop --docs-dir docs/ml/price_drop --seed 42

price-drop-eval:
	$(VENV_ML)/bin/python -m scripts.ml.price_drop.train --models-dir models/price_drop --docs-dir docs/ml/price_drop --seed 42 --eval-only

verify-price-drop-ml:
	$(VENV_ML)/bin/pytest -m ml -q tests/test_price_drop_ml.py

price-drop-notebook:
	$(VENV_ML)/bin/python -m scripts.ml.price_drop.export_notebook_diagnostics --models-dir models/price_drop --docs-dir docs/ml/price_drop --seed 42
	$(VENV_ANALISIS)/bin/python analisis/construir_notebook_price_drop.py

.PHONY: bench
bench:
	cd rust-ingestor && cargo build --release --locked --bins
	.venv/bin/python scripts/benchmark_ladder.py
