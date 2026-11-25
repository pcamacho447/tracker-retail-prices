import json
import shutil
import sys
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules, compute_rules_hash, REQUIRED_CONFIG_FILES, DEFAULT_CONFIG_DIR


def test_load_default_rules_deterministic():
    r1 = load_rules()
    r2 = load_rules()
    assert r1.version == r2.version
    assert r1.rules_hash == r2.rules_hash
    assert r1.version.startswith("v1.0.0+")
    assert len(r1.rules_hash) == 64
    assert "generico" in r1.marcas["genericas"]
    assert "onza" in r1.unidades["contenido"]
    assert "botella" in r1.envases["clases"]
    assert "vaso" in r1.envases["clases"]


def test_rules_hash_changes_on_single_byte_edit(tmp_path):
    cfg = tmp_path / "matching"
    shutil.copytree(DEFAULT_CONFIG_DIR, cfg)
    r1 = load_rules(cfg)

    p = cfg / "marcas.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data["alias"]["pruebatest"] = "prueba"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")

    r2 = load_rules(cfg)
    assert r1.rules_hash != r2.rules_hash
    assert r1.version != r2.version


def test_missing_required_file_raises(tmp_path):
    cfg = tmp_path / "matching"
    shutil.copytree(DEFAULT_CONFIG_DIR, cfg)
    (cfg / REQUIRED_CONFIG_FILES[0]).unlink()
    with pytest.raises(FileNotFoundError):
        load_rules(cfg)
