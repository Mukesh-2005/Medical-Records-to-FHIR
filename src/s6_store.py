"""Stage 6: one SQLite file per packet. Tables: packet, pages, extract_pages (the text facts quote), documents, facts, resources. The six queries are in queries.sql."""
import json
import os
import re
import sqlite3

from records import FACT_COLUMNS
from s5_fhir import dumps

QUERIES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'queries.sql')


def run(path, packet_id, pages, documents, facts, bundle, extract_pages=None, review_bundle=None):
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute('CREATE TABLE packet (packet_id TEXT PRIMARY KEY, page_count INTEGER)')
            db.execute('INSERT INTO packet VALUES (?, ?)', (packet_id, len(pages)))
            db.execute('CREATE TABLE documents (doc_id TEXT PRIMARY KEY, type TEXT, type_confidence REAL, boundary_confidence REAL, pages TEXT, doubts TEXT)')
            db.executemany('INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?)',
                           [(d['doc_id'], d['type'], d['type_confidence'], d['boundary_confidence'], json.dumps(d['pages']), json.dumps(d['doubts'])) for d in documents])
            db.execute('CREATE TABLE pages (page INTEGER PRIMARY KEY, doc_id TEXT, fate TEXT, page_type TEXT, text_source TEXT, text TEXT)')
            db.executemany('INSERT INTO pages VALUES (?, ?, ?, ?, ?, ?)', [(p['page'], p['doc_id'], p['fate'], p.get('page_type'), p.get('text_source'), p['text']) for p in pages])
            db.execute('CREATE TABLE extract_pages (page INTEGER PRIMARY KEY, text_source TEXT, text TEXT)')
            db.executemany('INSERT INTO extract_pages VALUES (?, ?, ?)', [(p['page'], p['text_source'], p['text']) for p in extract_pages or []])
            db.execute(f'CREATE TABLE facts ({", ".join(FACT_COLUMNS)}, PRIMARY KEY (fact_id))')
            db.executemany(f'INSERT INTO facts VALUES ({", ".join("?" * len(FACT_COLUMNS))})',
                           [[json.dumps(v) if isinstance(v, (dict, list)) else v for v in (getattr(f, c) for c in FACT_COLUMNS)] for f in facts])
            db.execute('CREATE TABLE resources (bundle TEXT, full_url TEXT, resource_type TEXT, json TEXT, PRIMARY KEY (bundle, full_url))')
            db.executemany('INSERT INTO resources VALUES (?, ?, ?, ?)',
                           [(name, e['fullUrl'], e['resource']['resourceType'], dumps(e['resource']))
                            for name, b in (('accepted', bundle), ('review', review_bundle)) for e in (b or {}).get('entry', [])])
        return {name: len(db.execute(sql, dict(page=1)).fetchall()) for name, sql in queries()}      # proof that all six run (page_facts: page 1)
    finally:
        db.close()


def queries():
    """[(name, sql)] from queries.sql: each query is introduced by a line '-- name: ...'."""
    with open(QUERIES, encoding='utf-8') as f:
        parts = re.split(r'^-- name:\s*(\S+)\s*$', f.read(), flags=re.M)
    return list(zip(parts[1::2], (p.strip() for p in parts[2::2])))
