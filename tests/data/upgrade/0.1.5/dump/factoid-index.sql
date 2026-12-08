PRAGMA application_id=0;
PRAGMA user_version=0;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67jd6m74akft','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jar66t40wp','--- --- # Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67jhcxympe1t','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jb97128jhe','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jb0b4v6h5k','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67js4x72871f','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jrtfepw6n4','--- --- # Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67jwcsxbvxxj','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jrc1hq3v6a','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67jz3f1v8vyv','March');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67jremzryjwy','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67k79ek9ja0t','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67k6qmmrj6tg','--- --- # Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67kbgp69w0jc','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67k6x7jqvtyk','Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('chunks','doc_92f8ceadc40bdc5c:c1','Remember that Vega now leads the Zeta trial too.');
INSERT INTO "fts" VALUES('entities','ent_01m9aa67s8z7vsazty','Remember');
INSERT INTO "fts" VALUES('facts','fact_01m9aa67s76w45sm7p','Remember that Vega now leads the Zeta trial too.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67jd6m74akft','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jar66t40wp','--- --- # Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jd6m74akft"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67jhcxympe1t','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jb97128jhe','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jd6m74akft", "ent_01m9aa67jhcxympe1t"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jb0b4v6h5k','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jd6m74akft"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67js4x72871f','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jrtfepw6n4','--- --- # Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jd6m74akft", "ent_01m9aa67js4x72871f"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67jwcsxbvxxj','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jrc1hq3v6a','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jd6m74akft", "ent_01m9aa67js4x72871f", "ent_01m9aa67jwcsxbvxxj"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67jz3f1v8vyv','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67jremzryjwy','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67js4x72871f", "ent_01m9aa67jz3f1v8vyv"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67k79ek9ja0t','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67k6qmmrj6tg','--- --- # Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67k79ek9ja0t"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67kbgp69w0jc','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67k6x7jqvtyk','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67k79ek9ja0t", "ent_01m9aa67kbgp69w0jc"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_92f8ceadc40bdc5c:c1','Remember that Vega now leads the Zeta trial too.','{"document_id": "doc_92f8ceadc40bdc5c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9aa67s8z7vsazty','Remember','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9aa67s76w45sm7p','Remember that Vega now leads the Zeta trial too.','{"class": "RiskObjection", "entity_ids": ["ent_01m9aa67jwcsxbvxxj", "ent_01m9aa67k79ek9ja0t", "ent_01m9aa67s8z7vsazty"], "traits": ["-"], "document_id": "doc_92f8ceadc40bdc5c"}',NULL);
COMMIT;
