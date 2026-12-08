PRAGMA application_id=0;
PRAGMA user_version=0;
BEGIN TRANSACTION;
CREATE VIRTUAL TABLE fts using fts5(ns unindexed, id unindexed, text);
INSERT INTO "fts" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy3d4ak8gq59','local/apollo-budget.md Apollo');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3az5v1bz8s','--- --- # Apollo budget');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy3kxbbewtkq','Orion');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3a4pxpwjzs','Orion holds the Apollo budget.');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3a591t7nzz','The budget is under review.');
INSERT INTO "fts" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy406ynhmkt2','local/apollo-kickoff.md');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3yyjpgmegs','--- --- # Apollo kickoff');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy45z08scmas','Vega');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3yd13gs7at','Vega leads the Apollo review.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy491xn698pq','March');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy3y18530w02','The review ends in March.');
INSERT INTO "fts" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy4jwnh99tt0','local/zeta-intro.md Zeta');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy4gg41y3zdv','--- --- # Zeta intro');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qy4s1a5s6whn','Lyra');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qy4ge0rs66n3','Lyra met the Zeta team. Zeta asked for a trial.');
INSERT INTO "fts" VALUES('chunks','doc_078633b1e10fbcf2:c1','Remember that Vega now leads the Zeta trial too.');
INSERT INTO "fts" VALUES('entities','ent_01m9a8qyam7x2w4yve','Remember');
INSERT INTO "fts" VALUES('facts','fact_01m9a8qyakj2s5fh5w','Remember that Vega now leads the Zeta trial too.');
CREATE TABLE rows (ns text, id text, text text, attrs text, vector blob,
               primary key (ns, id));
INSERT INTO "rows" VALUES('chunks','doc_103950f71fb5232c:c1','--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.','{"document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy3d4ak8gq59','local/apollo-budget.md Apollo','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3az5v1bz8s','--- --- # Apollo budget','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy3d4ak8gq59"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy3kxbbewtkq','Orion','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3a4pxpwjzs','Orion holds the Apollo budget.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy3d4ak8gq59", "ent_01m9a8qy3kxbbewtkq"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3a591t7nzz','The budget is under review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy3d4ak8gq59"], "traits": ["-"], "document_id": "doc_103950f71fb5232c"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_beadf07aaca6acee:c1','--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.','{"document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy406ynhmkt2','local/apollo-kickoff.md','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3yyjpgmegs','--- --- # Apollo kickoff','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy3d4ak8gq59", "ent_01m9a8qy406ynhmkt2"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy45z08scmas','Vega','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3yd13gs7at','Vega leads the Apollo review.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy3d4ak8gq59", "ent_01m9a8qy406ynhmkt2", "ent_01m9a8qy45z08scmas"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy491xn698pq','March','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy3y18530w02','The review ends in March.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy406ynhmkt2", "ent_01m9a8qy491xn698pq"], "traits": ["-"], "document_id": "doc_beadf07aaca6acee"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_aa2d8b2a9ba9a6ba:c1','--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','{"document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy4jwnh99tt0','local/zeta-intro.md Zeta','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy4gg41y3zdv','--- --- # Zeta intro','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy4jwnh99tt0"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qy4s1a5s6whn','Lyra','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qy4ge0rs66n3','Lyra met the Zeta team. Zeta asked for a trial.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy4jwnh99tt0", "ent_01m9a8qy4s1a5s6whn"], "traits": ["-"], "document_id": "doc_aa2d8b2a9ba9a6ba"}',NULL);
INSERT INTO "rows" VALUES('chunks','doc_078633b1e10fbcf2:c1','Remember that Vega now leads the Zeta trial too.','{"document_id": "doc_078633b1e10fbcf2"}',NULL);
INSERT INTO "rows" VALUES('entities','ent_01m9a8qyam7x2w4yve','Remember','{"class": "Entity"}',NULL);
INSERT INTO "rows" VALUES('facts','fact_01m9a8qyakj2s5fh5w','Remember that Vega now leads the Zeta trial too.','{"class": "RiskObjection", "entity_ids": ["ent_01m9a8qy45z08scmas", "ent_01m9a8qy4jwnh99tt0", "ent_01m9a8qyam7x2w4yve"], "traits": ["-"], "document_id": "doc_078633b1e10fbcf2"}',NULL);
COMMIT;
