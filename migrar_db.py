"""Copia todos os dados do SQLite local para o banco definido em DATABASE_URL (ex.: Postgres da Vercel/Neon).
Uso: DATABASE_URL=postgres://... python migrar_db.py [data/perfumaria.db]"""
import os, sys
from sqlalchemy import create_engine, MetaData, text
from app import app, db_url, engine_opts
from models import db

src = create_engine("sqlite:///" + (sys.argv[1] if len(sys.argv) > 1 else "data/perfumaria.db"))
with app.app_context():
    db.create_all()
    dst = db.engine
    meta = db.metadata
    with dst.begin() as d:
        for t in reversed(meta.sorted_tables):
            d.execute(t.delete())
        for t in meta.sorted_tables:
            rows = [dict(r._mapping) for r in src.connect().execute(t.select())]
            if rows:
                d.execute(t.insert(), rows)
            if dst.dialect.name == "postgresql" and "id" in t.c:
                d.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}','id'), COALESCE((SELECT MAX(id) FROM {t.name}),1))"))
            print(t.name, len(rows))
