PRAGMA application_id=0;
PRAGMA user_version=0;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnm03jnqkdew','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnkx027dmvnq','--- --- # Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnm6g8n0n3gp','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnkxwz7zjk7h','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnkxe1cxnsj7','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnmtdynmfcqw','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnmqkayhw3ej','--- --- # Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnmx9fmbq9a6','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnmqt64tpq4q','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnn2rjhcy35m','March');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnmqgwdmbsy5','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnnb14t5vspf','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnn9xga68rgb','--- --- # Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnnhevdzntv1','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnn9tg9656js','Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('chunks','doc_df14588092339243:c1','Remember that Vega now leads the Zeta trial too.');
INSERT INTO "fts" VALUES('entities','ent_01m9afdnnwg29zk48e','Remember');
INSERT INTO "fts" VALUES('facts','fact_01m9afdnnwvbt1fspv','Remember that Vega now leads the Zeta trial too.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnm03jnqkdew','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnkx027dmvnq','--- --- # Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnm03jnqkdew"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnm6g8n0n3gp','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnkxwz7zjk7h','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnm03jnqkdew", "ent_01m9afdnm6g8n0n3gp"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnkxe1cxnsj7','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnm03jnqkdew"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnmtdynmfcqw','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnmqkayhw3ej','--- --- # Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnm03jnqkdew", "ent_01m9afdnmtdynmfcqw"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnmx9fmbq9a6','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnmqt64tpq4q','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnm03jnqkdew", "ent_01m9afdnmtdynmfcqw", "ent_01m9afdnmx9fmbq9a6"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnn2rjhcy35m','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnmqgwdmbsy5','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnmtdynmfcqw", "ent_01m9afdnn2rjhcy35m"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnnb14t5vspf','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnn9xga68rgb','--- --- # Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnnb14t5vspf"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnnhevdzntv1','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnn9tg9656js','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnnb14t5vspf", "ent_01m9afdnnhevdzntv1"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_df14588092339243:c1','Remember that Vega now leads the Zeta trial too.','{"document_id": "doc_df14588092339243"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9afdnnwg29zk48e','Remember','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9afdnnwvbt1fspv','Remember that Vega now leads the Zeta trial too.','{"class": "RiskObjection", "entity_ids": ["ent_01m9afdnmx9fmbq9a6", "ent_01m9afdnnb14t5vspf", "ent_01m9afdnnwg29zk48e"], "traits": ["-"], "document_id": "doc_df14588092339243"}',NULL);
COMMIT;
