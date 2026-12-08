PRAGMA application_id=0;
PRAGMA user_version=1;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9hexc28sy47','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9hcww09nj0h','# Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9hn76s0wy44','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9hd94czsnwh','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9hd6z91aahn','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9j1jstabq6c','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9j0yn97mpsn','# Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9j6y9n2nmn8','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9j0n73ht912','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9j9c9vv9nan','March');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9j0kqbxtb3z','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9jkzm3v1v1y','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9jj3hznsmcg','# Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9a8r9js9qwa21d6','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9a8r9jjtr4fzvr1','Lyra met the Zeta team. Zeta asked for a trial.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','# Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9hexc28sy47','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9hcww09nj0h','# Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9hexc28sy47"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9hn76s0wy44','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9hd94czsnwh','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9hexc28sy47", "ent_01m9a8r9hn76s0wy44"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9hd6z91aahn','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9hexc28sy47"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9j1jstabq6c','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9j0yn97mpsn','# Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9hexc28sy47", "ent_01m9a8r9j1jstabq6c"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9j6y9n2nmn8','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9j0n73ht912','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9hexc28sy47", "ent_01m9a8r9j1jstabq6c", "ent_01m9a8r9j6y9n2nmn8"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9j9c9vv9nan','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9j0kqbxtb3z','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9j1jstabq6c", "ent_01m9a8r9j9c9vv9nan"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9jkzm3v1v1y','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9jj3hznsmcg','# Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9jkzm3v1v1y"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8r9js9qwa21d6','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8r9jjtr4fzvr1','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8r9jkzm3v1v1y", "ent_01m9a8r9js9qwa21d6"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
COMMIT;
