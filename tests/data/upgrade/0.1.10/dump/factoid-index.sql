PRAGMA application_id=0;
PRAGMA user_version=1;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6mxfwwkk7h7m','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mxd2kz0c839','# Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6mxz1vyctgp2','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mxdm8tmhzge','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mxd040d0qjy','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6mz7v8gsx9z2','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mz5cvekshkj','# Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6mzm9h5v4x49','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mz521944wes','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6mzrqrnem5ww','March');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6mz5yjpbqd5a','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6n08fsgzm3ga','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6n07xdpzzekm','# Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9aa6n0p89mjq4hs','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9aa6n07pptsrw4h','Lyra met the Zeta team. Zeta asked for a trial.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6mxfwwkk7h7m','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mxd2kz0c839','# Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mxfwwkk7h7m"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6mxz1vyctgp2','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mxdm8tmhzge','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mxfwwkk7h7m", "ent_01m9aa6mxz1vyctgp2"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mxd040d0qjy','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mxfwwkk7h7m"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6mz7v8gsx9z2','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mz5cvekshkj','# Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mxfwwkk7h7m", "ent_01m9aa6mz7v8gsx9z2"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6mzm9h5v4x49','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mz521944wes','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mxfwwkk7h7m", "ent_01m9aa6mz7v8gsx9z2", "ent_01m9aa6mzm9h5v4x49"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6mzrqrnem5ww','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6mz5yjpbqd5a','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6mz7v8gsx9z2", "ent_01m9aa6mzrqrnem5ww"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6n08fsgzm3ga','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6n07xdpzzekm','# Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6n08fsgzm3ga"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa6n0p89mjq4hs','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa6n07pptsrw4h','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa6n08fsgzm3ga", "ent_01m9aa6n0p89mjq4hs"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
COMMIT;
