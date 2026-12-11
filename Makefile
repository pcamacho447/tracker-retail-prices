.PHONY: verify verify-rust verify-py gate release daily daily-dry-run install-timer tablas subido historial kpis kpis-backfill tercera-revision fichas fichas-dry-run identidad-migrate identidad identidad-dry-run identidad-backup identidad-verify-recovery identidad-candidatos revisar-cola revisar-cola-resumen auditar-provisionales identidad-dismiss-mkt-queue auditar-conflictos equivalentes analisis reporte-semanal demo ml-setup ml-train ml-eval verify-ml ml-export-human ml-recalibrate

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
	install -D -m644 ops/systemd/retail-intel-serving-export.service $(HOME)/.config/systemd/user/retail-intel-serving-export.service
	install -D -m644 ops/systemd/retail-intel-fail-notify@.service $(HOME)/.config/systemd/user/retail-intel-fail-notify@.service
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
EXPLORE_FRAC ?= 0.0
EXPLORE_SEED ?= 42

identidad-candidatos:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.probabilistico --retailer $(if $(RETAILER),$(RETAILER),all) --max-pending $(MAX_PENDING) --explore-frac $(EXPLORE_FRAC) --explore-seed $(EXPLORE_SEED)

RETAILER ?=
REASON ?=

revisar-cola:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.revisar $(if $(RETAILER),--retailer $(RETAILER)) $(if $(REASON),--reason $(REASON)) $(if $(SOLO_INEI),--solo-inei) $(if $(SOLO_EQUIV),--solo-equivalentes) $(if $(SOLO_RESIDUO),--solo-residuo) $(if $(ORDEN),--orden $(ORDEN)) $(if $(MIN_TIENDAS),--min-tiendas-cand $(MIN_TIENDAS)) $(if $(DEPTO),--departamento "$(DEPTO)") $(if $(INCLUIR_MKT),--incluir-marketplace) $(if $(LIMITE),--limite $(LIMITE))

revisar-cola-resumen:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.revisar --resumen $(if $(RETAILER),--retailer $(RETAILER)) $(if $(REASON),--reason $(REASON))

auditar-provisionales:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.auditar_provisionales

identidad-dismiss-mkt-queue:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.matching.identidad --dismiss-marketplace-queue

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
	$(VENV_ML)/bin/pytest -m ml -q tests/test_ml_pipeline.py tests/test_ml_recalibration_and_export.py

ml-export-human:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; .venv/bin/python -m scripts.ml.export_human_labels --out data/ml/human_labels/latest.jsonl

ml-recalibrate:
	$(VENV_ML)/bin/python -m scripts.ml.recalibrate_matcher --base-model models/catboost_v2 --fixtures tests/fixtures/matching --human-labels data/ml/human_labels/latest.jsonl --out-dir models/catboost_v2.1 --strict-gates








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

.PHONY: bench serving-setup serving-export serving-publish serving-up serving-down serving-obs-up serving-obs-down serving-obs-validate verify-serving web-setup web-gen-types verify-web verify-e2e
bench:
	cd rust-ingestor && cargo build --release --locked --bins
	.venv/bin/python scripts/benchmark_ladder.py

VENV_SERVING ?= $(HOME)/.local/share/venvs/retail-serving
_GIT_COMMON_DATA := $(patsubst %/.git,%/data,$(shell git rev-parse --git-common-dir 2>/dev/null))
SERVING_DATA_DIR ?= $(if $(wildcard data/tablas/precios),data,$(if $(wildcard $(_GIT_COMMON_DATA)/tablas/precios),$(_GIT_COMMON_DATA),data))
SERVING_OUT_DIR ?= data/serving
SERVING_FLAGS ?= --skip-typesense
SERVING_PUBLISH_FLAGS ?= --require-typesense

serving-setup:
	@if [ ! -d "$(VENV_SERVING)" ]; then \
		uv venv --python 3.12 $(VENV_SERVING); \
	fi
	uv pip install --python $(VENV_SERVING)/bin/python -r services/serving-exporter/requirements.txt -r services/catalog-deals-service/requirements.txt -r services/basket-optimizer-service/requirements.txt
	uv pip install --python $(VENV_SERVING)/bin/python --no-deps -e packages/pricing-core-py -e services/serving-exporter -e services/catalog-deals-service -e services/basket-optimizer-service
	uv pip install --python $(VENV_SERVING)/bin/python -e services/user-account-service

serving-export:
	$(VENV_SERVING)/bin/python -m serving_exporter.build --data-dir $(SERVING_DATA_DIR) --out-dir $(SERVING_OUT_DIR) $(SERVING_FLAGS)

serving-publish:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; $(VENV_SERVING)/bin/python -m serving_exporter.publish --data-dir $(SERVING_DATA_DIR) --out-dir $(SERVING_OUT_DIR) $(SERVING_PUBLISH_FLAGS)

serving-up:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; docker compose -f docker-compose.serving.yml up -d --build

serving-down:
	docker compose -f docker-compose.serving.yml down

serving-obs-up:
	set -a; [ -f $(HOME)/.config/retail-intel-pe/env ] && . $(HOME)/.config/retail-intel-pe/env; set +a; docker compose -f docker-compose.serving.yml --profile obs up -d

serving-obs-down:
	docker compose -f docker-compose.serving.yml --profile obs stop grafana prometheus alertmanager alert-bridge

serving-obs-validate:
	docker compose -f docker-compose.serving.yml --profile obs config -q
	docker run --rm --entrypoint promtool -v "$(CURDIR)/ops/serving/prometheus.yml:/etc/prometheus/prometheus.yml:ro" -v "$(CURDIR)/ops/serving/alert_rules.yml:/etc/prometheus/alert_rules.yml:ro" prom/prometheus:v2.55.1 check config /etc/prometheus/prometheus.yml
	docker run --rm --entrypoint promtool -v "$(CURDIR)/ops/serving/alert_rules.yml:/etc/prometheus/alert_rules.yml:ro" prom/prometheus:v2.55.1 check rules /etc/prometheus/alert_rules.yml
	docker run --rm --entrypoint amtool -v "$(CURDIR)/ops/serving/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" prom/alertmanager:v0.35.1 check-config /etc/alertmanager/alertmanager.yml

verify-serving:
	$(VENV_SERVING)/bin/pytest -o addopts="" -q tests/test_pricing_core.py tests/test_serving_contracts.py tests/test_serving_exporter.py tests/test_serving_publish.py tests/test_catalog_deals_service.py tests/test_basket_optimizer_service.py tests/test_user_account_service.py tests/test_repo_hygiene.py tests/test_notificador.py tests/test_alert_bridge.py tests/test_ops_alerting.py
	$(VENV_SERVING)/bin/ruff check packages/ services/ tests/test_pricing_core.py tests/test_serving_contracts.py tests/test_serving_exporter.py tests/test_serving_publish.py tests/test_catalog_deals_service.py tests/test_basket_optimizer_service.py tests/test_user_account_service.py tests/test_notificador.py tests/test_alert_bridge.py tests/test_ops_alerting.py
	$(VENV_SERVING)/bin/mypy packages/ services/

web-setup:
	cd apps/web && npm ci && npx playwright install chromium

web-gen-types:
	cd apps/web && npm run gen:types

verify-web:
	cd apps/web && npm run lint && npm run test && npm run build

verify-e2e:
	cd apps/web && npm run test:e2e
