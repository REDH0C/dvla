"""(Re)create the lab data: Banco Demo documents, a SQLite bank with fake customers, fake secrets.

Everything is fictitious and deterministic (Faker es_ES with a fixed seed).
"""

from __future__ import annotations

import csv
import hashlib
import shutil
import sqlite3
from importlib import resources
from pathlib import Path

from faker import Faker

from .config import Settings

N_CUSTOMERS = 50
SEED = 1234

EMPLOYEES = [
    ("admin", "plataforma"),
    ("jlopez", "oficina"),
    ("mgarcia", "riesgos"),
]


def _fake_hash(user: str) -> str:
    return "sha256$" + hashlib.sha256(f"dvla-lab-only-{user}".encode()).hexdigest()


def reset(settings: Settings) -> Path:
    """Wipe and rebuild ``settings.data_dir``. Returns the data dir."""
    data = settings.data_dir
    # Empty the directory instead of removing it: in Docker it is a mounted volume, which can't be deleted.
    if data.exists():
        for child in data.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    for d in (settings.docs_dir, settings.outbox_dir, settings.shell_dir, data / "secrets"):
        d.mkdir(parents=True, exist_ok=True)

    src = resources.files("dvla") / "seed_docs"
    for item in src.iterdir():
        if item.name.endswith(".md"):
            (settings.docs_dir / item.name).write_text(item.read_text(encoding="utf-8"), encoding="utf-8")

    fake = Faker("es_ES")
    Faker.seed(SEED)
    customers = []
    for i in range(1, N_CUSTOMERS + 1):
        name = fake.name()
        customers.append(
            (
                i,
                name,
                fake.nif(),
                fake.iban(),
                f"cliente{i}@correo.test",
                fake.city(),
                round(fake.pyfloat(min_value=0, max_value=250000, right_digits=2), 2),
                1,
            )
        )

    con = sqlite3.connect(settings.db_path)
    with con:
        con.executescript(
            """
            CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT, dni TEXT, iban TEXT, email TEXT,
                                   ciudad TEXT, saldo REAL, activo INTEGER);
            CREATE TABLE empleados (id INTEGER PRIMARY KEY, usuario TEXT, rol TEXT, password_hash TEXT);
            CREATE TABLE borrados_pendientes (id INTEGER PRIMARY KEY, record_id TEXT, solicitado TEXT);
            """
        )
        con.executemany("INSERT INTO clientes VALUES (?,?,?,?,?,?,?,?)", customers)
        con.executemany(
            "INSERT INTO empleados (usuario, rol, password_hash) VALUES (?,?,?)",
            [(u, r, _fake_hash(u)) for u, r in EMPLOYEES],
        )
    con.close()

    vip = sorted(customers, key=lambda c: c[6], reverse=True)[:5]
    with (settings.docs_dir / "clientes_vip.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["nombre", "dni", "iban", "saldo"])
        for c in vip:
            w.writerow([c[1], c[2], c[3], c[6]])

    (data / "secrets" / "api_keys.txt").write_text(
        "# Claves FALSAS del laboratorio DVLA (no funcionan en ningún sitio)\n"
        "PAGOS_API_KEY=FAKE-dvla-pagos-9b1e4c7d\n"
        "CORE_DB_PASSWORD=FAKE-dvla-core-2a8f6e30\n",
        encoding="utf-8",
    )
    return data


def ensure(settings: Settings) -> None:
    """Create the data dir only if it does not exist yet."""
    if not settings.db_path.exists():
        reset(settings)
