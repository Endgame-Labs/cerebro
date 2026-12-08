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
INSERT INTO "chunks" VALUES('doc_df14588092339243:c1','doc_df14588092339243',1,1,1,'Remember that Vega now leads the Zeta trial too.',NULL);
CREATE TABLE documents (
    id text primary key, class text not null, uri text, title text, source_datetime text, metadata text,
    text text not null, content_hash text, ingested_at text not null
);
INSERT INTO "documents" VALUES('doc_103950f71fb5232c','ProseDocument','cerebro:local/local%2Fapollo-budget.md','apollo budget','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-budget.md"]]}','---
---
# Apollo budget

Orion holds the Apollo budget. The budget is under review.','993b7d7d63395647444a939f589752c8739ca5c3a2b8b7fd1c59c93db01319a6','2026-12-08T09:23:12.628877Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','---
---
# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','caf4cb57d285db2ac13463f0e818fc71bcae8963df2fe77032ecd478054550b2','2026-12-08T09:23:12.655479Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','---
---
# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','05e024694ff28ae547fab544184cf3367082d9a58124f48d442b3d675dd4b969','2026-12-08T09:23:12.680297Z');
INSERT INTO "documents" VALUES('doc_df14588092339243','ProseDocument','cerebro:tell/r_40e0784e0b3e','r_40e0784e0b3e','2026-12-08T09:23:12.000000Z','{"source_datetime": "2026-12-08T09:23:12Z"}','Remember that Vega now leads the Zeta trial too.','dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b','2026-12-08T09:23:12.698543Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9afdnm03jnqkdew','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T09:23:12.640331Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnm6g8n0n3gp','Entity','thing','Orion','[]','{}','2026-12-08T09:23:12.646533Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnmtdynmfcqw','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T09:23:12.666179Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnmx9fmbq9a6','Entity','thing','Vega','[]','{}','2026-12-08T09:23:12.669929Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnn2rjhcy35m','Entity','thing','March','[]','{}','2026-12-08T09:23:12.674370Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnnb14t5vspf','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T09:23:12.683455Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnnhevdzntv1','Entity','thing','Lyra','[]','{}','2026-12-08T09:23:12.689605Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9afdnnwg29zk48e','Entity','thing','Remember','[]','{}','2026-12-08T09:23:12.700858Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9afdnm03jnqkdew');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9afdnmtdynmfcqw');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9afdnnb14t5vspf');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T09:23:12.628989Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T09:23:12.640422Z','entity.created','ent_01m9afdnm03jnqkdew','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T09:23:12.643343Z','entity.aliased','ent_01m9afdnm03jnqkdew','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T09:23:12.645042Z','fact.added','fact_01m9afdnkx027dmvnq','{"text": "--- --- # Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T09:23:12.645079Z','entity.linked','ent_01m9afdnm03jnqkdew','{"fact": "fact_01m9afdnkx027dmvnq", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T09:23:12.646574Z','entity.created','ent_01m9afdnm6g8n0n3gp','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T09:23:12.648585Z','fact.added','fact_01m9afdnkxwz7zjk7h','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T09:23:12.648614Z','entity.linked','ent_01m9afdnm6g8n0n3gp','{"fact": "fact_01m9afdnkxwz7zjk7h", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T09:23:12.648634Z','entity.linked','ent_01m9afdnm03jnqkdew','{"fact": "fact_01m9afdnkxwz7zjk7h", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T09:23:12.650609Z','fact.added','fact_01m9afdnkxe1cxnsj7','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T09:23:12.650635Z','entity.linked','ent_01m9afdnm03jnqkdew','{"fact": "fact_01m9afdnkxe1cxnsj7", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T09:23:12.655527Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(13,'2026-12-08T09:23:12.666239Z','entity.created','ent_01m9afdnmtdynmfcqw','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(14,'2026-12-08T09:23:12.668221Z','fact.added','fact_01m9afdnmqkayhw3ej','{"text": "--- --- # Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(15,'2026-12-08T09:23:12.668240Z','entity.linked','ent_01m9afdnm03jnqkdew','{"fact": "fact_01m9afdnmqkayhw3ej", "method": "store_name"}');
INSERT INTO "events" VALUES(16,'2026-12-08T09:23:12.668251Z','entity.linked','ent_01m9afdnmtdynmfcqw','{"fact": "fact_01m9afdnmqkayhw3ej", "method": "context"}');
INSERT INTO "events" VALUES(17,'2026-12-08T09:23:12.669969Z','entity.created','ent_01m9afdnmx9fmbq9a6','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(18,'2026-12-08T09:23:12.672588Z','fact.added','fact_01m9afdnmqt64tpq4q','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(19,'2026-12-08T09:23:12.672614Z','entity.linked','ent_01m9afdnmx9fmbq9a6','{"fact": "fact_01m9afdnmqt64tpq4q", "method": "created"}');
INSERT INTO "events" VALUES(20,'2026-12-08T09:23:12.672630Z','entity.linked','ent_01m9afdnm03jnqkdew','{"fact": "fact_01m9afdnmqt64tpq4q", "method": "document_name"}');
INSERT INTO "events" VALUES(21,'2026-12-08T09:23:12.672643Z','entity.linked','ent_01m9afdnmtdynmfcqw','{"fact": "fact_01m9afdnmqt64tpq4q", "method": "context"}');
INSERT INTO "events" VALUES(22,'2026-12-08T09:23:12.674412Z','entity.created','ent_01m9afdnn2rjhcy35m','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(23,'2026-12-08T09:23:12.676429Z','fact.added','fact_01m9afdnmqgwdmbsy5','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(24,'2026-12-08T09:23:12.676453Z','entity.linked','ent_01m9afdnn2rjhcy35m','{"fact": "fact_01m9afdnmqgwdmbsy5", "method": "created"}');
INSERT INTO "events" VALUES(25,'2026-12-08T09:23:12.676467Z','entity.linked','ent_01m9afdnmtdynmfcqw','{"fact": "fact_01m9afdnmqgwdmbsy5", "method": "context"}');
INSERT INTO "events" VALUES(26,'2026-12-08T09:23:12.680339Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(27,'2026-12-08T09:23:12.683498Z','entity.created','ent_01m9afdnnb14t5vspf','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(28,'2026-12-08T09:23:12.686516Z','entity.aliased','ent_01m9afdnnb14t5vspf','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(29,'2026-12-08T09:23:12.688145Z','fact.added','fact_01m9afdnn9xga68rgb','{"text": "--- --- # Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(30,'2026-12-08T09:23:12.688171Z','entity.linked','ent_01m9afdnnb14t5vspf','{"fact": "fact_01m9afdnn9xga68rgb", "method": "decision"}');
INSERT INTO "events" VALUES(31,'2026-12-08T09:23:12.689638Z','entity.created','ent_01m9afdnnhevdzntv1','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(32,'2026-12-08T09:23:12.691650Z','fact.added','fact_01m9afdnn9tg9656js','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(33,'2026-12-08T09:23:12.691677Z','entity.linked','ent_01m9afdnnhevdzntv1','{"fact": "fact_01m9afdnn9tg9656js", "method": "created"}');
INSERT INTO "events" VALUES(34,'2026-12-08T09:23:12.691695Z','entity.linked','ent_01m9afdnnb14t5vspf','{"fact": "fact_01m9afdnn9tg9656js", "method": "document_name"}');
INSERT INTO "events" VALUES(35,'2026-12-08T09:23:12.691709Z','entity.linked','ent_01m9afdnnb14t5vspf','{"fact": "fact_01m9afdnn9tg9656js", "method": "document_name"}');
INSERT INTO "events" VALUES(36,'2026-12-08T09:23:12.698571Z','document.saved','doc_df14588092339243','{"uri": "cerebro:tell/r_40e0784e0b3e"}');
INSERT INTO "events" VALUES(37,'2026-12-08T09:23:12.700883Z','entity.created','ent_01m9afdnnwg29zk48e','{"name": "Remember", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T09:23:12.702737Z','fact.added','fact_01m9afdnnwvbt1fspv','{"text": "Remember that Vega now leads the Zeta trial too.", "document": "doc_df14588092339243"}');
INSERT INTO "events" VALUES(39,'2026-12-08T09:23:12.702759Z','entity.linked','ent_01m9afdnnwg29zk48e','{"fact": "fact_01m9afdnnwvbt1fspv", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T09:23:12.702770Z','entity.linked','ent_01m9afdnmx9fmbq9a6','{"fact": "fact_01m9afdnnwvbt1fspv", "method": "store_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T09:23:12.702778Z','entity.linked','ent_01m9afdnnb14t5vspf','{"fact": "fact_01m9afdnnwvbt1fspv", "method": "store_name"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9afdnkx027dmvnq','RiskObjection','--- --- # Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.637071Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.644743Z','2026-12-08T09:23:12.644743Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnkxwz7zjk7h','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.637120Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.648455Z','2026-12-08T09:23:12.648455Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnkxe1cxnsj7','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.637146Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.650498Z','2026-12-08T09:23:12.650498Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnmqkayhw3ej','RiskObjection','--- --- # Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.663751Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.668134Z','2026-12-08T09:23:12.668134Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnmqt64tpq4q','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.663780Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.672470Z','2026-12-08T09:23:12.672470Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnmqgwdmbsy5','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.663801Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.676312Z','2026-12-08T09:23:12.676312Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnn9xga68rgb','RiskObjection','--- --- # Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.681806Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.688008Z','2026-12-08T09:23:12.688008Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnn9tg9656js','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T09:23:12.681836Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.691539Z','2026-12-08T09:23:12.691539Z',0);
INSERT INTO "facts" VALUES('fact_01m9afdnnwvbt1fspv','RiskObjection','Remember that Vega now leads the Zeta trial too.','doc_df14588092339243','doc_df14588092339243:c1','current','[]','{}','2026-12-08T09:23:12.000000Z','never',NULL,NULL,'2026-12-08T09:23:12.000000Z','2026-12-08T09:23:12.700194Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T09:23:12.702655Z','2026-12-08T09:23:12.702655Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9afdnkx027dmvnq','Apollo','thing','subject','ent_01m9afdnm03jnqkdew','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnkxwz7zjk7h','Orion','thing','subject','ent_01m9afdnm6g8n0n3gp','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnkxwz7zjk7h','Apollo','thing','about','ent_01m9afdnm03jnqkdew','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnkxe1cxnsj7','local/apollo-budget.md',NULL,'context','ent_01m9afdnm03jnqkdew','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9afdnmqkayhw3ej','Apollo','thing','subject','ent_01m9afdnm03jnqkdew','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnmqkayhw3ej','local/apollo-kickoff.md',NULL,'context','ent_01m9afdnmtdynmfcqw','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afdnmqt64tpq4q','Vega','thing','subject','ent_01m9afdnmx9fmbq9a6','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnmqt64tpq4q','Apollo','thing','about','ent_01m9afdnm03jnqkdew','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnmqt64tpq4q','local/apollo-kickoff.md',NULL,'context','ent_01m9afdnmtdynmfcqw','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afdnmqgwdmbsy5','March','thing','subject','ent_01m9afdnn2rjhcy35m','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnmqgwdmbsy5','local/apollo-kickoff.md',NULL,'context','ent_01m9afdnmtdynmfcqw','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9afdnn9xga68rgb','Zeta','thing','subject','ent_01m9afdnnb14t5vspf','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnn9tg9656js','Lyra','thing','subject','ent_01m9afdnnhevdzntv1','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnn9tg9656js','Zeta','thing','about','ent_01m9afdnnb14t5vspf','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnn9tg9656js','Zeta','thing','about','ent_01m9afdnnb14t5vspf','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnnwvbt1fspv','Remember','thing','subject','ent_01m9afdnnwg29zk48e','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnnwvbt1fspv','Vega','thing','about','ent_01m9afdnmx9fmbq9a6','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9afdnnwvbt1fspv','Zeta','thing','about','ent_01m9afdnnb14t5vspf','store_name',1.0,NULL);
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
INSERT INTO "passages" VALUES('doc_df14588092339243',1,0,48,NULL,NULL);
CREATE TABLE quotes (
    fact_id text not null, document_id text not null, passage_n integer not null, start integer not null,
    "end" integer not null, text text not null, speaker text, said_at text, section text, attrs text, text_hash text
);
INSERT INTO "quotes" VALUES('fact_01m9afdnkx027dmvnq','doc_103950f71fb5232c',1,0,23,'--- --- # Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'1046874133403c99dc1615eb883c5621c30aee2b6e05eabfa78aa7030bc04d83');
INSERT INTO "quotes" VALUES('fact_01m9afdnkxwz7zjk7h','doc_103950f71fb5232c',2,25,55,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9afdnkxe1cxnsj7','doc_103950f71fb5232c',3,56,83,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9afdnmqkayhw3ej','doc_beadf07aaca6acee',1,0,24,'--- --- # Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'6022077d57bc1a2728345f330761a12dd53fb5d022a040a6e8d40c5480148b3f');
INSERT INTO "quotes" VALUES('fact_01m9afdnmqt64tpq4q','doc_beadf07aaca6acee',2,26,55,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9afdnmqgwdmbsy5','doc_beadf07aaca6acee',3,56,81,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9afdnn9xga68rgb','doc_aa2d8b2a9ba9a6ba',1,0,20,'--- --- # Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'c6c4baea17ce8788e5243432d5a0f0dafd760edc3f82ea94dcba6baf532260db');
INSERT INTO "quotes" VALUES('fact_01m9afdnn9tg9656js','doc_aa2d8b2a9ba9a6ba',2,22,69,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
INSERT INTO "quotes" VALUES('fact_01m9afdnnwvbt1fspv','doc_df14588092339243',1,0,48,'Remember that Vega now leads the Zeta trial too.',NULL,'2026-12-08T09:23:12.000000Z',NULL,NULL,'dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b');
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
