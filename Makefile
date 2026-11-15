.PHONY: verify verify-rust verify-py gate release daily daily-dry-run install-timer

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
	.venv/bin/python scripts/daily_run.py

daily-dry-run:
	.venv/bin/python scripts/daily_run.py --dry-run

install-timer:
	install -D -m644 ops/systemd/retail-intel-daily.service $(HOME)/.config/systemd/user/retail-intel-daily.service
	install -D -m644 ops/systemd/retail-intel-daily.timer $(HOME)/.config/systemd/user/retail-intel-daily.timer
	systemctl --user daemon-reload

