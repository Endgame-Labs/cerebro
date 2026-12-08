PRAGMA application_id=0;
PRAGMA user_version=1;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4fnd34d7ahy','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4fjeb8b4rsy','# Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4g3nv3zrj4t','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4fjh8fz3sg2','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4fjb9b6bdnj','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4gw6845eha3','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4gt2nvqt3br','# Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4h2g0vqrq52','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4gt114esm8d','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4h5ayedhxy3','March');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4gtsvb023rd','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4hge37t9qpq','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4herba5ak5b','# Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4hpc426j370','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4hepkt28r2p','Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('chunks','doc_c309510c2ae3c63c:c1','Remember that Vega now leads the Zeta trial too.');
INSERT INTO "fts" VALUES('entities','ent_01m9afd4j1beqx1g0k','Remember');
INSERT INTO "fts" VALUES('facts','fact_01m9afd4j1wvhg4kms','Remember that Vega now leads the Zeta trial too.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4fnd34d7ahy','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4fjeb8b4rsy','# Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4fnd34d7ahy"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4g3nv3zrj4t','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4fjh8fz3sg2','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4fnd34d7ahy", "ent_01m9afd4g3nv3zrj4t"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4fjb9b6bdnj','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4fnd34d7ahy"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4gw6845eha3','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4gt2nvqt3br','# Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4fnd34d7ahy", "ent_01m9afd4gw6845eha3"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4h2g0vqrq52','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4gt114esm8d','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4fnd34d7ahy", "ent_01m9afd4gw6845eha3", "ent_01m9afd4h2g0vqrq52"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4h5ayedhxy3','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4gtsvb023rd','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4gw6845eha3", "ent_01m9afd4h5ayedhxy3"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4hge37t9qpq','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4herba5ak5b','# Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4hge37t9qpq"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4hpc426j370','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4hepkt28r2p','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4hge37t9qpq", "ent_01m9afd4hpc426j370"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_c309510c2ae3c63c:c1','Remember that Vega now leads the Zeta trial too.','{"document_id": "doc_c309510c2ae3c63c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afd4j1beqx1g0k','Remember','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afd4j1wvhg4kms','Remember that Vega now leads the Zeta trial too.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afd4h2g0vqrq52", "ent_01m9afd4hge37t9qpq", "ent_01m9afd4j1beqx1g0k"], "traits": ["-"], "document_id": "doc_c309510c2ae3c63c"}',NULL);
COMMIT;
