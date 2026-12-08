PRAGMA application_id=0;
PRAGMA user_version=0;
BEGIN TRANSACTION;
CREATE TABLE chunks (
    id text primary key, document_id text not null, n integer not null, first_passage integer not null,
    last_passage integer not null, text text not null, situation text
);
INSERT INTO "chunks" VALUES('doc_103950f71fb5232c:c1','doc_103950f71fb5232c',1,1,3,'# Apollo budget

Orion holds the Apollo budget.

The budget is under review.',NULL);
INSERT INTO "chunks" VALUES('doc_beadf07aaca6acee:c1','doc_beadf07aaca6acee',1,1,3,'# Apollo kickoff

Vega leads the Apollo review.

The review ends in March.',NULL);
INSERT INTO "chunks" VALUES('doc_aa2d8b2a9ba9a6ba:c1','doc_aa2d8b2a9ba9a6ba',1,1,2,'# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.',NULL);
INSERT INTO "chunks" VALUES('doc_c309510c2ae3c63c:c1','doc_c309510c2ae3c63c',1,1,1,'Remember that Vega now leads the Zeta trial too.',NULL);
CREATE TABLE documents (
    id text primary key, class text not null, uri text, title text, source_datetime text, metadata text,
    text text not null, content_hash text, ingested_at text not null
);
INSERT INTO "documents" VALUES('doc_103950f71fb5232c','ProseDocument','cerebro:local/local%2Fapollo-budget.md','apollo budget','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-budget.md"]]}','# Apollo budget

Orion holds the Apollo budget. The budget is under review.','e57a2d8ebb8d348d8e913d9e1aec07aaa175554bba45a2dbef7fdb56823ab3ff','2026-12-08T09:22:55.077749Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','f6b8d3404cbd93b1a07a84241fc5b198b7a867f417f2d2d6cc0e93bb76c4422d','2026-12-08T09:22:55.121950Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','bd0b51a71f5da716031e155b625b722793e5247147a4b1e9b61653b460ff6c7d','2026-12-08T09:22:55.149255Z');
INSERT INTO "documents" VALUES('doc_c309510c2ae3c63c','ProseDocument','cerebro:tell/r_a227acac362a','r a227acac362a','2026-12-08T09:22:55.000000Z','{"source_datetime": "2026-12-08T09:22:55Z"}','Remember that Vega now leads the Zeta trial too.','dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b','2026-12-08T09:22:55.167255Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9afd4fnd34d7ahy','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T09:22:55.093166Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4g3nv3zrj4t','Entity','thing','Orion','[]','{}','2026-12-08T09:22:55.107411Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4gw6845eha3','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T09:22:55.132328Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4h2g0vqrq52','Entity','thing','Vega','[]','{}','2026-12-08T09:22:55.138345Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4h5ayedhxy3','Entity','thing','March','[]','{}','2026-12-08T09:22:55.142068Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4hge37t9qpq','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T09:22:55.152094Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4hpc426j370','Entity','thing','Lyra','[]','{}','2026-12-08T09:22:55.158208Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afd4j1beqx1g0k','Entity','thing','Remember','[]','{}','2026-12-08T09:22:55.169882Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9afd4fnd34d7ahy');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9afd4gw6845eha3');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9afd4hge37t9qpq');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T09:22:55.077866Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T09:22:55.093260Z','entity.created','ent_01m9afd4fnd34d7ahy','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T09:22:55.097835Z','entity.aliased','ent_01m9afd4fnd34d7ahy','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T09:22:55.104217Z','fact.added','fact_01m9afd4fjeb8b4rsy','{"text": "# Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T09:22:55.104254Z','entity.linked','ent_01m9afd4fnd34d7ahy','{"fact": "fact_01m9afd4fjeb8b4rsy", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T09:22:55.107447Z','entity.created','ent_01m9afd4g3nv3zrj4t','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T09:22:55.109190Z','fact.added','fact_01m9afd4fjh8fz3sg2','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T09:22:55.109209Z','entity.linked','ent_01m9afd4g3nv3zrj4t','{"fact": "fact_01m9afd4fjh8fz3sg2", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T09:22:55.109220Z','entity.linked','ent_01m9afd4fnd34d7ahy','{"fact": "fact_01m9afd4fjh8fz3sg2", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T09:22:55.110865Z','fact.added','fact_01m9afd4fjb9b6bdnj','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T09:22:55.110882Z','entity.linked','ent_01m9afd4fnd34d7ahy','{"fact": "fact_01m9afd4fjb9b6bdnj", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T09:22:55.114957Z','fact.updated','fact_01m9afd4fjeb8b4rsy','{"status": "current"}');
INSERT INTO "events" VALUES(13,'2026-12-08T09:22:55.115639Z','fact.updated','fact_01m9afd4fjh8fz3sg2','{"status": "current"}');
INSERT INTO "events" VALUES(14,'2026-12-08T09:22:55.116885Z','fact.updated','fact_01m9afd4fjb9b6bdnj','{"status": "current"}');
INSERT INTO "events" VALUES(15,'2026-12-08T09:22:55.121997Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(16,'2026-12-08T09:22:55.132382Z','entity.created','ent_01m9afd4gw6845eha3','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(17,'2026-12-08T09:22:55.136773Z','fact.added','fact_01m9afd4gt2nvqt3br','{"text": "# Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(18,'2026-12-08T09:22:55.136798Z','entity.linked','ent_01m9afd4fnd34d7ahy','{"fact": "fact_01m9afd4gt2nvqt3br", "method": "store_name"}');
INSERT INTO "events" VALUES(19,'2026-12-08T09:22:55.136812Z','entity.linked','ent_01m9afd4gw6845eha3','{"fact": "fact_01m9afd4gt2nvqt3br", "method": "context"}');
INSERT INTO "events" VALUES(20,'2026-12-08T09:22:55.138383Z','entity.created','ent_01m9afd4h2g0vqrq52','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(21,'2026-12-08T09:22:55.140595Z','fact.added','fact_01m9afd4gt114esm8d','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(22,'2026-12-08T09:22:55.140617Z','entity.linked','ent_01m9afd4h2g0vqrq52','{"fact": "fact_01m9afd4gt114esm8d", "method": "created"}');
INSERT INTO "events" VALUES(23,'2026-12-08T09:22:55.140631Z','entity.linked','ent_01m9afd4fnd34d7ahy','{"fact": "fact_01m9afd4gt114esm8d", "method": "document_name"}');
INSERT INTO "events" VALUES(24,'2026-12-08T09:22:55.140644Z','entity.linked','ent_01m9afd4gw6845eha3','{"fact": "fact_01m9afd4gt114esm8d", "method": "context"}');
INSERT INTO "events" VALUES(25,'2026-12-08T09:22:55.142107Z','entity.created','ent_01m9afd4h5ayedhxy3','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(26,'2026-12-08T09:22:55.143876Z','fact.added','fact_01m9afd4gtsvb023rd','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(27,'2026-12-08T09:22:55.143898Z','entity.linked','ent_01m9afd4h5ayedhxy3','{"fact": "fact_01m9afd4gtsvb023rd", "method": "created"}');
INSERT INTO "events" VALUES(28,'2026-12-08T09:22:55.143913Z','entity.linked','ent_01m9afd4gw6845eha3','{"fact": "fact_01m9afd4gtsvb023rd", "method": "context"}');
INSERT INTO "events" VALUES(29,'2026-12-08T09:22:55.145232Z','fact.updated','fact_01m9afd4gt2nvqt3br','{"status": "current"}');
INSERT INTO "events" VALUES(30,'2026-12-08T09:22:55.145818Z','fact.updated','fact_01m9afd4gt114esm8d','{"status": "current"}');
INSERT INTO "events" VALUES(31,'2026-12-08T09:22:55.146329Z','fact.updated','fact_01m9afd4gtsvb023rd','{"status": "current"}');
INSERT INTO "events" VALUES(32,'2026-12-08T09:22:55.149294Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(33,'2026-12-08T09:22:55.152144Z','entity.created','ent_01m9afd4hge37t9qpq','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(34,'2026-12-08T09:22:55.155551Z','entity.aliased','ent_01m9afd4hge37t9qpq','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(35,'2026-12-08T09:22:55.156916Z','fact.added','fact_01m9afd4herba5ak5b','{"text": "# Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(36,'2026-12-08T09:22:55.156936Z','entity.linked','ent_01m9afd4hge37t9qpq','{"fact": "fact_01m9afd4herba5ak5b", "method": "decision"}');
INSERT INTO "events" VALUES(37,'2026-12-08T09:22:55.158246Z','entity.created','ent_01m9afd4hpc426j370','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T09:22:55.159874Z','fact.added','fact_01m9afd4hepkt28r2p','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(39,'2026-12-08T09:22:55.159892Z','entity.linked','ent_01m9afd4hpc426j370','{"fact": "fact_01m9afd4hepkt28r2p", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T09:22:55.159905Z','entity.linked','ent_01m9afd4hge37t9qpq','{"fact": "fact_01m9afd4hepkt28r2p", "method": "document_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T09:22:55.159919Z','entity.linked','ent_01m9afd4hge37t9qpq','{"fact": "fact_01m9afd4hepkt28r2p", "method": "document_name"}');
INSERT INTO "events" VALUES(42,'2026-12-08T09:22:55.161215Z','fact.updated','fact_01m9afd4herba5ak5b','{"status": "current"}');
INSERT INTO "events" VALUES(43,'2026-12-08T09:22:55.161600Z','fact.updated','fact_01m9afd4hepkt28r2p','{"status": "current"}');
INSERT INTO "events" VALUES(44,'2026-12-08T09:22:55.167303Z','document.saved','doc_c309510c2ae3c63c','{"uri": "cerebro:tell/r_a227acac362a"}');
INSERT INTO "events" VALUES(45,'2026-12-08T09:22:55.169918Z','entity.created','ent_01m9afd4j1beqx1g0k','{"name": "Remember", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(46,'2026-12-08T09:22:55.171840Z','fact.added','fact_01m9afd4j1wvhg4kms','{"text": "Remember that Vega now leads the Zeta trial too.", "document": "doc_c309510c2ae3c63c"}');
INSERT INTO "events" VALUES(47,'2026-12-08T09:22:55.171858Z','entity.linked','ent_01m9afd4j1beqx1g0k','{"fact": "fact_01m9afd4j1wvhg4kms", "method": "created"}');
INSERT INTO "events" VALUES(48,'2026-12-08T09:22:55.171869Z','entity.linked','ent_01m9afd4h2g0vqrq52','{"fact": "fact_01m9afd4j1wvhg4kms", "method": "store_name"}');
INSERT INTO "events" VALUES(49,'2026-12-08T09:22:55.171878Z','entity.linked','ent_01m9afd4hge37t9qpq','{"fact": "fact_01m9afd4j1wvhg4kms", "method": "store_name"}');
INSERT INTO "events" VALUES(50,'2026-12-08T09:22:55.172866Z','fact.updated','fact_01m9afd4j1wvhg4kms','{"status": "current"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9afd4fjeb8b4rsy','RiskObjection','# Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.090287Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.103454Z','2026-12-08T09:22:55.114918Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4fjh8fz3sg2','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.090336Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.109098Z','2026-12-08T09:22:55.115533Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4fjb9b6bdnj','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.090360Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.110793Z','2026-12-08T09:22:55.116845Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4gt2nvqt3br','RiskObjection','# Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.130499Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.136643Z','2026-12-08T09:22:55.145203Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4gt114esm8d','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.130535Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.140485Z','2026-12-08T09:22:55.145784Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4gtsvb023rd','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.130561Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.143763Z','2026-12-08T09:22:55.146296Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4herba5ak5b','RiskObjection','# Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.150829Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.156831Z','2026-12-08T09:22:55.161190Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4hepkt28r2p','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:22:55.150862Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.159786Z','2026-12-08T09:22:55.161584Z',0);
INSERT INTO "facts" VALUES('fact_01m9afd4j1wvhg4kms','RiskObjection','Remember that Vega now leads the Zeta trial too.','doc_c309510c2ae3c63c','doc_c309510c2ae3c63c:c1','current','[]','{}','2026-12-08T09:22:55.000000Z','never',NULL,NULL,'2026-12-08T09:22:55.000000Z','2026-12-08T09:22:55.169108Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:22:55.171755Z','2026-12-08T09:22:55.172832Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9afd4fjeb8b4rsy','Apollo','thing','subject','ent_01m9afd4fnd34d7ahy','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4fjh8fz3sg2','Orion','thing','subject','ent_01m9afd4g3nv3zrj4t','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4fjh8fz3sg2','Apollo','thing','about','ent_01m9afd4fnd34d7ahy','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4fjb9b6bdnj','local/apollo-budget.md',NULL,'context','ent_01m9afd4fnd34d7ahy','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9afd4gt2nvqt3br','Apollo','thing','subject','ent_01m9afd4fnd34d7ahy','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4gt2nvqt3br','local/apollo-kickoff.md',NULL,'context','ent_01m9afd4gw6845eha3','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afd4gt114esm8d','Vega','thing','subject','ent_01m9afd4h2g0vqrq52','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4gt114esm8d','Apollo','thing','about','ent_01m9afd4fnd34d7ahy','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4gt114esm8d','local/apollo-kickoff.md',NULL,'context','ent_01m9afd4gw6845eha3','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afd4gtsvb023rd','March','thing','subject','ent_01m9afd4h5ayedhxy3','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4gtsvb023rd','local/apollo-kickoff.md',NULL,'context','ent_01m9afd4gw6845eha3','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afd4herba5ak5b','Zeta','thing','subject','ent_01m9afd4hge37t9qpq','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4hepkt28r2p','Lyra','thing','subject','ent_01m9afd4hpc426j370','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4hepkt28r2p','Zeta','thing','about','ent_01m9afd4hge37t9qpq','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4hepkt28r2p','Zeta','thing','about','ent_01m9afd4hge37t9qpq','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4j1wvhg4kms','Remember','thing','subject','ent_01m9afd4j1beqx1g0k','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4j1wvhg4kms','Vega','thing','about','ent_01m9afd4h2g0vqrq52','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afd4j1wvhg4kms','Zeta','thing','about','ent_01m9afd4hge37t9qpq','store_name',1.0,NULL);
CREATE TABLE passages (
    document_id text not null, n integer not null, start integer not null, "end" integer not null,
    speaker text, said_at text, primary key (document_id, n)
);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',1,0,15,NULL,NULL);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',2,17,47,NULL,NULL);
INSERT INTO "passages" VALUES('doc_103950f71fb5232c',3,48,75,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',1,0,16,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',2,18,47,NULL,NULL);
INSERT INTO "passages" VALUES('doc_beadf07aaca6acee',3,48,73,NULL,NULL);
INSERT INTO "passages" VALUES('doc_aa2d8b2a9ba9a6ba',1,0,12,NULL,NULL);
INSERT INTO "passages" VALUES('doc_aa2d8b2a9ba9a6ba',2,14,61,NULL,NULL);
INSERT INTO "passages" VALUES('doc_c309510c2ae3c63c',1,0,48,NULL,NULL);
CREATE TABLE quotes (
    fact_id text not null, document_id text not null, passage_n integer not null, start integer not null,
    "end" integer not null, text text not null, speaker text, said_at text, section text, attrs text, text_hash text
);
INSERT INTO "quotes" VALUES('fact_01m9afd4fjeb8b4rsy','doc_103950f71fb5232c',1,0,15,'# Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'a2741463dab1ea107e71c2c50a8cded82d4d611f38803a5433addf3573e09b50');
INSERT INTO "quotes" VALUES('fact_01m9afd4fjh8fz3sg2','doc_103950f71fb5232c',2,17,47,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9afd4fjb9b6bdnj','doc_103950f71fb5232c',3,48,75,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9afd4gt2nvqt3br','doc_beadf07aaca6acee',1,0,16,'# Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'59f61e4c4f86383850d50df2a28318581fa1b429dee1d15b38ecfe5fbe8dfcfa');
INSERT INTO "quotes" VALUES('fact_01m9afd4gt114esm8d','doc_beadf07aaca6acee',2,18,47,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9afd4gtsvb023rd','doc_beadf07aaca6acee',3,48,73,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9afd4herba5ak5b','doc_aa2d8b2a9ba9a6ba',1,0,12,'# Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'86babd242cde0594f31135e5e6a4500825c309c7b467266c06fbad56c6c2f9c3');
INSERT INTO "quotes" VALUES('fact_01m9afd4hepkt28r2p','doc_aa2d8b2a9ba9a6ba',2,14,61,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
INSERT INTO "quotes" VALUES('fact_01m9afd4j1wvhg4kms','doc_c309510c2ae3c63c',1,0,48,'Remember that Vega now leads the Zeta trial too.',NULL,'2026-12-08T09:22:55.000000Z',NULL,NULL,'dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b');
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
INSERT INTO "sqlite_sequence" VALUES('events',50);
COMMIT;
