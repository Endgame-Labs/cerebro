PRAGMA application_id=0;
PRAGMA user_version=0;
BEGIN TRANSACTION;
CREATE TABLE chunks (
    id text primary key, document_id text not null, n integer not null, first_passage integer not null,
    last_passage integer not null, text text not null, situation text
);
INSERT INTO "chunks" VALUES('doc_103950f71fb5232c:c1','doc_103950f71fb5232c',1,1,3,'--- --- # Apollo budget

Orion holds the Apollo budget.

The budget is under review.',NULL);
INSERT INTO "chunks" VALUES('doc_beadf07aaca6acee:c1','doc_beadf07aaca6acee',1,1,3,'--- --- # Apollo kickoff

Vega leads the Apollo review.

The review ends in March.',NULL);
INSERT INTO "chunks" VALUES('doc_aa2d8b2a9ba9a6ba:c1','doc_aa2d8b2a9ba9a6ba',1,1,2,'--- --- # Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.',NULL);
INSERT INTO "chunks" VALUES('doc_078633b1e10fbcf2:c1','doc_078633b1e10fbcf2',1,1,1,'Remember that Vega now leads the Zeta trial too.',NULL);
CREATE TABLE documents (
    id text primary key, class text not null, uri text, title text, source_datetime text, metadata text,
    text text not null, content_hash text, ingested_at text not null
);
INSERT INTO "documents" VALUES('doc_103950f71fb5232c','ProseDocument','cerebro:local/local%2Fapollo-budget.md','apollo budget','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-budget.md"]]}','---
---
# Apollo budget

Orion holds the Apollo budget. The budget is under review.','993b7d7d63395647444a939f589752c8739ca5c3a2b8b7fd1c59c93db01319a6','2026-12-08T07:26:28.962223Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','---
---
# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','caf4cb57d285db2ac13463f0e818fc71bcae8963df2fe77032ecd478054550b2','2026-12-08T07:26:28.988709Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','---
---
# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','05e024694ff28ae547fab544184cf3367082d9a58124f48d442b3d675dd4b969','2026-12-08T07:26:29.007108Z');
INSERT INTO "documents" VALUES('doc_078633b1e10fbcf2','ProseDocument','cerebro:tell/r_af507b3aec78','r af507b3aec78','2026-12-08T07:26:29.000000Z','{"source_datetime": "2026-12-08T07:26:29Z"}','Remember that Vega now leads the Zeta trial too.','dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b','2026-12-08T07:26:29.201557Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9a8qy3d4ak8gq59','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T07:26:28.973179Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy3kxbbewtkq','Entity','thing','Orion','[]','{}','2026-12-08T07:26:28.979792Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy406ynhmkt2','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T07:26:28.992969Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy45z08scmas','Entity','thing','Vega','[]','{}','2026-12-08T07:26:28.997626Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy491xn698pq','Entity','thing','March','[]','{}','2026-12-08T07:26:29.001577Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy4jwnh99tt0','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T07:26:29.011005Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qy4s1a5s6whn','Entity','thing','Lyra','[]','{}','2026-12-08T07:26:29.017476Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8qyam7x2w4yve','Entity','thing','Remember','[]','{}','2026-12-08T07:26:29.205023Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9a8qy3d4ak8gq59');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9a8qy406ynhmkt2');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9a8qy4jwnh99tt0');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T07:26:28.962328Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T07:26:28.973272Z','entity.created','ent_01m9a8qy3d4ak8gq59','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T07:26:28.976169Z','entity.aliased','ent_01m9a8qy3d4ak8gq59','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T07:26:28.978062Z','fact.added','fact_01m9a8qy3az5v1bz8s','{"text": "--- --- # Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T07:26:28.978101Z','entity.linked','ent_01m9a8qy3d4ak8gq59','{"fact": "fact_01m9a8qy3az5v1bz8s", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T07:26:28.979838Z','entity.created','ent_01m9a8qy3kxbbewtkq','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T07:26:28.981983Z','fact.added','fact_01m9a8qy3a4pxpwjzs','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T07:26:28.982065Z','entity.linked','ent_01m9a8qy3kxbbewtkq','{"fact": "fact_01m9a8qy3a4pxpwjzs", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T07:26:28.982093Z','entity.linked','ent_01m9a8qy3d4ak8gq59','{"fact": "fact_01m9a8qy3a4pxpwjzs", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T07:26:28.984310Z','fact.added','fact_01m9a8qy3a591t7nzz','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T07:26:28.984336Z','entity.linked','ent_01m9a8qy3d4ak8gq59','{"fact": "fact_01m9a8qy3a591t7nzz", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T07:26:28.988753Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(13,'2026-12-08T07:26:28.993021Z','entity.created','ent_01m9a8qy406ynhmkt2','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(14,'2026-12-08T07:26:28.995518Z','fact.added','fact_01m9a8qy3yyjpgmegs','{"text": "--- --- # Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(15,'2026-12-08T07:26:28.995540Z','entity.linked','ent_01m9a8qy3d4ak8gq59','{"fact": "fact_01m9a8qy3yyjpgmegs", "method": "store_name"}');
INSERT INTO "events" VALUES(16,'2026-12-08T07:26:28.995554Z','entity.linked','ent_01m9a8qy406ynhmkt2','{"fact": "fact_01m9a8qy3yyjpgmegs", "method": "context"}');
INSERT INTO "events" VALUES(17,'2026-12-08T07:26:28.997668Z','entity.created','ent_01m9a8qy45z08scmas','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(18,'2026-12-08T07:26:28.999924Z','fact.added','fact_01m9a8qy3yd13gs7at','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(19,'2026-12-08T07:26:28.999949Z','entity.linked','ent_01m9a8qy45z08scmas','{"fact": "fact_01m9a8qy3yd13gs7at", "method": "created"}');
INSERT INTO "events" VALUES(20,'2026-12-08T07:26:28.999964Z','entity.linked','ent_01m9a8qy3d4ak8gq59','{"fact": "fact_01m9a8qy3yd13gs7at", "method": "document_name"}');
INSERT INTO "events" VALUES(21,'2026-12-08T07:26:28.999977Z','entity.linked','ent_01m9a8qy406ynhmkt2','{"fact": "fact_01m9a8qy3yd13gs7at", "method": "context"}');
INSERT INTO "events" VALUES(22,'2026-12-08T07:26:29.001645Z','entity.created','ent_01m9a8qy491xn698pq','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(23,'2026-12-08T07:26:29.003571Z','fact.added','fact_01m9a8qy3y18530w02','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(24,'2026-12-08T07:26:29.003635Z','entity.linked','ent_01m9a8qy491xn698pq','{"fact": "fact_01m9a8qy3y18530w02", "method": "created"}');
INSERT INTO "events" VALUES(25,'2026-12-08T07:26:29.003654Z','entity.linked','ent_01m9a8qy406ynhmkt2','{"fact": "fact_01m9a8qy3y18530w02", "method": "context"}');
INSERT INTO "events" VALUES(26,'2026-12-08T07:26:29.007149Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(27,'2026-12-08T07:26:29.011057Z','entity.created','ent_01m9a8qy4jwnh99tt0','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(28,'2026-12-08T07:26:29.014109Z','entity.aliased','ent_01m9a8qy4jwnh99tt0','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(29,'2026-12-08T07:26:29.015860Z','fact.added','fact_01m9a8qy4gg41y3zdv','{"text": "--- --- # Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(30,'2026-12-08T07:26:29.015886Z','entity.linked','ent_01m9a8qy4jwnh99tt0','{"fact": "fact_01m9a8qy4gg41y3zdv", "method": "decision"}');
INSERT INTO "events" VALUES(31,'2026-12-08T07:26:29.017515Z','entity.created','ent_01m9a8qy4s1a5s6whn','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(32,'2026-12-08T07:26:29.019636Z','fact.added','fact_01m9a8qy4ge0rs66n3','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(33,'2026-12-08T07:26:29.019666Z','entity.linked','ent_01m9a8qy4s1a5s6whn','{"fact": "fact_01m9a8qy4ge0rs66n3", "method": "created"}');
INSERT INTO "events" VALUES(34,'2026-12-08T07:26:29.019683Z','entity.linked','ent_01m9a8qy4jwnh99tt0','{"fact": "fact_01m9a8qy4ge0rs66n3", "method": "document_name"}');
INSERT INTO "events" VALUES(35,'2026-12-08T07:26:29.019697Z','entity.linked','ent_01m9a8qy4jwnh99tt0','{"fact": "fact_01m9a8qy4ge0rs66n3", "method": "document_name"}');
INSERT INTO "events" VALUES(36,'2026-12-08T07:26:29.201630Z','document.saved','doc_078633b1e10fbcf2','{"uri": "cerebro:tell/r_af507b3aec78"}');
INSERT INTO "events" VALUES(37,'2026-12-08T07:26:29.205058Z','entity.created','ent_01m9a8qyam7x2w4yve','{"name": "Remember", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T07:26:29.207850Z','fact.added','fact_01m9a8qyakj2s5fh5w','{"text": "Remember that Vega now leads the Zeta trial too.", "document": "doc_078633b1e10fbcf2"}');
INSERT INTO "events" VALUES(39,'2026-12-08T07:26:29.207875Z','entity.linked','ent_01m9a8qyam7x2w4yve','{"fact": "fact_01m9a8qyakj2s5fh5w", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T07:26:29.207890Z','entity.linked','ent_01m9a8qy45z08scmas','{"fact": "fact_01m9a8qyakj2s5fh5w", "method": "store_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T07:26:29.207902Z','entity.linked','ent_01m9a8qy4jwnh99tt0','{"fact": "fact_01m9a8qyakj2s5fh5w", "method": "store_name"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9a8qy3az5v1bz8s','RiskObjection','--- --- # Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.970157Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:28.977708Z','2026-12-08T07:26:28.977708Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy3a4pxpwjzs','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.970203Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:28.981844Z','2026-12-08T07:26:28.981844Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy3a591t7nzz','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.970225Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:28.984202Z','2026-12-08T07:26:28.984202Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy3yyjpgmegs','RiskObjection','--- --- # Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.990316Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:28.995410Z','2026-12-08T07:26:28.995410Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy3yd13gs7at','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.990345Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:28.999807Z','2026-12-08T07:26:28.999807Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy3y18530w02','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:28.990374Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:29.003446Z','2026-12-08T07:26:29.003446Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy4gg41y3zdv','RiskObjection','--- --- # Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:29.008911Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:29.015744Z','2026-12-08T07:26:29.015744Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qy4ge0rs66n3','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:29.008943Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:29.019480Z','2026-12-08T07:26:29.019480Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8qyakj2s5fh5w','RiskObjection','Remember that Vega now leads the Zeta trial too.','doc_078633b1e10fbcf2','doc_078633b1e10fbcf2:c1','current','[]','{}','2026-12-08T07:26:29.000000Z','never',NULL,NULL,'2026-12-08T07:26:29.000000Z','2026-12-08T07:26:29.204006Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:29.207724Z','2026-12-08T07:26:29.207724Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3az5v1bz8s','Apollo','thing','subject','ent_01m9a8qy3d4ak8gq59','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3a4pxpwjzs','Orion','thing','subject','ent_01m9a8qy3kxbbewtkq','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3a4pxpwjzs','Apollo','thing','about','ent_01m9a8qy3d4ak8gq59','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3a591t7nzz','local/apollo-budget.md',NULL,'context','ent_01m9a8qy3d4ak8gq59','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9a8qy3yyjpgmegs','Apollo','thing','subject','ent_01m9a8qy3d4ak8gq59','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3yyjpgmegs','local/apollo-kickoff.md',NULL,'context','ent_01m9a8qy406ynhmkt2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8qy3yd13gs7at','Vega','thing','subject','ent_01m9a8qy45z08scmas','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3yd13gs7at','Apollo','thing','about','ent_01m9a8qy3d4ak8gq59','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3yd13gs7at','local/apollo-kickoff.md',NULL,'context','ent_01m9a8qy406ynhmkt2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8qy3y18530w02','March','thing','subject','ent_01m9a8qy491xn698pq','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy3y18530w02','local/apollo-kickoff.md',NULL,'context','ent_01m9a8qy406ynhmkt2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8qy4gg41y3zdv','Zeta','thing','subject','ent_01m9a8qy4jwnh99tt0','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy4ge0rs66n3','Lyra','thing','subject','ent_01m9a8qy4s1a5s6whn','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy4ge0rs66n3','Zeta','thing','about','ent_01m9a8qy4jwnh99tt0','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qy4ge0rs66n3','Zeta','thing','about','ent_01m9a8qy4jwnh99tt0','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qyakj2s5fh5w','Remember','thing','subject','ent_01m9a8qyam7x2w4yve','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qyakj2s5fh5w','Vega','thing','about','ent_01m9a8qy45z08scmas','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8qyakj2s5fh5w','Zeta','thing','about','ent_01m9a8qy4jwnh99tt0','store_name',1.0,NULL);
CREATE TABLE passages (
    document_id text not null, n integer not null, start integer not null, "end" integer not null,
    speaker text, said_at text, primary key (document_id, n)
);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',1,0,23,NULL,NULL);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',2,25,55,NULL,NULL);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',3,56,83,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',1,0,24,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',2,26,55,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',3,56,81,NULL,NULL);
INSERT INTO "passages" VALUES('doc_aa2d8b2a9ba9a6ba',1,0,20,NULL,NULL);
INSERT INTO "passages" VALUES('doc_aa2d8b2a9ba9a6ba',2,22,69,NULL,NULL);
INSERT INTO "passages" VALUES('doc_078633b1e10fbcf2',1,0,48,NULL,NULL);
CREATE TABLE quotes (
    fact_id text not null, document_id text not null, passage_n integer not null, start integer not null,
    "end" integer not null, text text not null, speaker text, said_at text, section text, attrs text, text_hash text
);
INSERT INTO "quotes" VALUES('fact_01m9a8qy3az5v1bz8s','doc_103950f71fb5232c',1,0,23,'--- --- # Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'1046874133403c99dc1615eb883c5621c30aee2b6e05eabfa78aa7030bc04d83');
INSERT INTO "quotes" VALUES('fact_01m9a8qy3a4pxpwjzs','doc_103950f71fb5232c',2,25,55,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9a8qy3a591t7nzz','doc_103950f71fb5232c',3,56,83,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9a8qy3yyjpgmegs','doc_beadf07aaca6acee',1,0,24,'--- --- # Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'6022077d57bc1a2728345f330761a12dd53fb5d022a040a6e8d40c5480148b3f');
INSERT INTO "quotes" VALUES('fact_01m9a8qy3yd13gs7at','doc_beadf07aaca6acee',2,26,55,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9a8qy3y18530w02','doc_beadf07aaca6acee',3,56,81,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9a8qy4gg41y3zdv','doc_aa2d8b2a9ba9a6ba',1,0,20,'--- --- # Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'c6c4baea17ce8788e5243432d5a0f0dafd760edc3f82ea94dcba6baf532260db');
INSERT INTO "quotes" VALUES('fact_01m9a8qy4ge0rs66n3','doc_aa2d8b2a9ba9a6ba',2,22,69,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
INSERT INTO "quotes" VALUES('fact_01m9a8qyakj2s5fh5w','doc_078633b1e10fbcf2',1,0,48,'Remember that Vega now leads the Zeta trial too.',NULL,'2026-12-08T07:26:29.000000Z',NULL,NULL,'dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b');
CREATE TABLE relations (
    fact_id text not null, other_id text not null, relation text not null, at text not null,
    primary key (fact_id, other_id, relation)
);
CREATE TABLE revisions (
    document_id text not null, n integer not null, text text not null, metadata text, source_datetime text,
    saved_at text not null, primary key (document_id, n)
);
CREATE INDEX facts_document on facts(document_id);
CREATE INDEX facts_status on facts(status);
CREATE INDEX quotes_fact on quotes(fact_id);
CREATE INDEX mentions_fact on mentions(fact_id);
CREATE INDEX mentions_entity on mentions(entity_id);
CREATE INDEX entities_name on entities(lower(name));
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('events',41);
COMMIT;
