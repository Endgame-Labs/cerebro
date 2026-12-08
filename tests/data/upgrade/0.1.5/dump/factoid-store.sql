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
INSERT INTO "chunks" VALUES('doc_92f8ceadc40bdc5c:c1','doc_92f8ceadc40bdc5c',1,1,1,'Remember that Vega now leads the Zeta trial too.',NULL);
CREATE TABLE documents (
    id text primary key, class text not null, uri text, title text, source_datetime text, metadata text,
    text text not null, content_hash text, ingested_at text not null
);
INSERT INTO "documents" VALUES('doc_103950f71fb5232c','ProseDocument','cerebro:local/local%2Fapollo-budget.md','apollo budget','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-budget.md"]]}','---
---
# Apollo budget

Orion holds the Apollo budget. The budget is under review.','993b7d7d63395647444a939f589752c8739ca5c3a2b8b7fd1c59c93db01319a6','2026-12-08T07:51:45.989279Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','---
---
# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','caf4cb57d285db2ac13463f0e818fc71bcae8963df2fe77032ecd478054550b2','2026-12-08T07:51:46.007427Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','---
---
# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','05e024694ff28ae547fab544184cf3367082d9a58124f48d442b3d675dd4b969','2026-12-08T07:51:46.021315Z');
INSERT INTO "documents" VALUES('doc_92f8ceadc40bdc5c','ProseDocument','cerebro:tell/r_96d66d5d3bc5','r_96d66d5d3bc5','2026-12-08T07:51:46.000000Z','{"source_datetime": "2026-12-08T07:51:46Z"}','Remember that Vega now leads the Zeta trial too.','dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b','2026-12-08T07:51:46.210615Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9aa67jd6m74akft','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T07:51:45.997272Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67jhcxympe1t','Entity','thing','Orion','[]','{}','2026-12-08T07:51:46.001694Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67js4x72871f','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T07:51:46.009979Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67jwcsxbvxxj','Entity','thing','Vega','[]','{}','2026-12-08T07:51:46.012854Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67jz3f1v8vyv','Entity','thing','March','[]','{}','2026-12-08T07:51:46.015480Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67k79ek9ja0t','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T07:51:46.023632Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67kbgp69w0jc','Entity','thing','Lyra','[]','{}','2026-12-08T07:51:46.027998Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa67s8z7vsazty','Entity','thing','Remember','[]','{}','2026-12-08T07:51:46.216183Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9aa67jd6m74akft');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9aa67js4x72871f');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9aa67k79ek9ja0t');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T07:51:45.989360Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T07:51:45.997340Z','entity.created','ent_01m9aa67jd6m74akft','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T07:51:45.999352Z','entity.aliased','ent_01m9aa67jd6m74akft','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T07:51:46.000608Z','fact.added','fact_01m9aa67jar66t40wp','{"text": "--- --- # Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T07:51:46.000627Z','entity.linked','ent_01m9aa67jd6m74akft','{"fact": "fact_01m9aa67jar66t40wp", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T07:51:46.001723Z','entity.created','ent_01m9aa67jhcxympe1t','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T07:51:46.003147Z','fact.added','fact_01m9aa67jb97128jhe','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T07:51:46.003173Z','entity.linked','ent_01m9aa67jhcxympe1t','{"fact": "fact_01m9aa67jb97128jhe", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T07:51:46.003186Z','entity.linked','ent_01m9aa67jd6m74akft','{"fact": "fact_01m9aa67jb97128jhe", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T07:51:46.004567Z','fact.added','fact_01m9aa67jb0b4v6h5k','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T07:51:46.004582Z','entity.linked','ent_01m9aa67jd6m74akft','{"fact": "fact_01m9aa67jb0b4v6h5k", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T07:51:46.007459Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(13,'2026-12-08T07:51:46.010036Z','entity.created','ent_01m9aa67js4x72871f','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(14,'2026-12-08T07:51:46.011826Z','fact.added','fact_01m9aa67jrtfepw6n4','{"text": "--- --- # Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(15,'2026-12-08T07:51:46.011842Z','entity.linked','ent_01m9aa67jd6m74akft','{"fact": "fact_01m9aa67jrtfepw6n4", "method": "store_name"}');
INSERT INTO "events" VALUES(16,'2026-12-08T07:51:46.011852Z','entity.linked','ent_01m9aa67js4x72871f','{"fact": "fact_01m9aa67jrtfepw6n4", "method": "context"}');
INSERT INTO "events" VALUES(17,'2026-12-08T07:51:46.012900Z','entity.created','ent_01m9aa67jwcsxbvxxj','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(18,'2026-12-08T07:51:46.014356Z','fact.added','fact_01m9aa67jrc1hq3v6a','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(19,'2026-12-08T07:51:46.014372Z','entity.linked','ent_01m9aa67jwcsxbvxxj','{"fact": "fact_01m9aa67jrc1hq3v6a", "method": "created"}');
INSERT INTO "events" VALUES(20,'2026-12-08T07:51:46.014383Z','entity.linked','ent_01m9aa67jd6m74akft','{"fact": "fact_01m9aa67jrc1hq3v6a", "method": "document_name"}');
INSERT INTO "events" VALUES(21,'2026-12-08T07:51:46.014392Z','entity.linked','ent_01m9aa67js4x72871f','{"fact": "fact_01m9aa67jrc1hq3v6a", "method": "context"}');
INSERT INTO "events" VALUES(22,'2026-12-08T07:51:46.015506Z','entity.created','ent_01m9aa67jz3f1v8vyv','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(23,'2026-12-08T07:51:46.016802Z','fact.added','fact_01m9aa67jremzryjwy','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(24,'2026-12-08T07:51:46.016818Z','entity.linked','ent_01m9aa67jz3f1v8vyv','{"fact": "fact_01m9aa67jremzryjwy", "method": "created"}');
INSERT INTO "events" VALUES(25,'2026-12-08T07:51:46.016828Z','entity.linked','ent_01m9aa67js4x72871f','{"fact": "fact_01m9aa67jremzryjwy", "method": "context"}');
INSERT INTO "events" VALUES(26,'2026-12-08T07:51:46.021344Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(27,'2026-12-08T07:51:46.023788Z','entity.created','ent_01m9aa67k79ek9ja0t','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(28,'2026-12-08T07:51:46.025905Z','entity.aliased','ent_01m9aa67k79ek9ja0t','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(29,'2026-12-08T07:51:46.026979Z','fact.added','fact_01m9aa67k6qmmrj6tg','{"text": "--- --- # Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(30,'2026-12-08T07:51:46.027001Z','entity.linked','ent_01m9aa67k79ek9ja0t','{"fact": "fact_01m9aa67k6qmmrj6tg", "method": "decision"}');
INSERT INTO "events" VALUES(31,'2026-12-08T07:51:46.028025Z','entity.created','ent_01m9aa67kbgp69w0jc','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(32,'2026-12-08T07:51:46.029292Z','fact.added','fact_01m9aa67k6x7jqvtyk','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(33,'2026-12-08T07:51:46.029311Z','entity.linked','ent_01m9aa67kbgp69w0jc','{"fact": "fact_01m9aa67k6x7jqvtyk", "method": "created"}');
INSERT INTO "events" VALUES(34,'2026-12-08T07:51:46.029322Z','entity.linked','ent_01m9aa67k79ek9ja0t','{"fact": "fact_01m9aa67k6x7jqvtyk", "method": "document_name"}');
INSERT INTO "events" VALUES(35,'2026-12-08T07:51:46.029333Z','entity.linked','ent_01m9aa67k79ek9ja0t','{"fact": "fact_01m9aa67k6x7jqvtyk", "method": "document_name"}');
INSERT INTO "events" VALUES(36,'2026-12-08T07:51:46.210654Z','document.saved','doc_92f8ceadc40bdc5c','{"uri": "cerebro:tell/r_96d66d5d3bc5"}');
INSERT INTO "events" VALUES(37,'2026-12-08T07:51:46.216225Z','entity.created','ent_01m9aa67s8z7vsazty','{"name": "Remember", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T07:51:46.223193Z','fact.added','fact_01m9aa67s76w45sm7p','{"text": "Remember that Vega now leads the Zeta trial too.", "document": "doc_92f8ceadc40bdc5c"}');
INSERT INTO "events" VALUES(39,'2026-12-08T07:51:46.223226Z','entity.linked','ent_01m9aa67s8z7vsazty','{"fact": "fact_01m9aa67s76w45sm7p", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T07:51:46.223242Z','entity.linked','ent_01m9aa67jwcsxbvxxj','{"fact": "fact_01m9aa67s76w45sm7p", "method": "store_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T07:51:46.223253Z','entity.linked','ent_01m9aa67k79ek9ja0t','{"fact": "fact_01m9aa67s76w45sm7p", "method": "store_name"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9aa67jar66t40wp','RiskObjection','--- --- # Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:45.995019Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.000418Z','2026-12-08T07:51:46.000418Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67jb97128jhe','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:45.995056Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.003061Z','2026-12-08T07:51:46.003061Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67jb0b4v6h5k','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:45.995075Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.004499Z','2026-12-08T07:51:46.004499Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67jrtfepw6n4','RiskObjection','--- --- # Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:46.008809Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.011754Z','2026-12-08T07:51:46.011754Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67jrc1hq3v6a','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:46.008829Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.014280Z','2026-12-08T07:51:46.014280Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67jremzryjwy','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:46.008843Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.016731Z','2026-12-08T07:51:46.016731Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67k6qmmrj6tg','RiskObjection','--- --- # Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:46.022491Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.026894Z','2026-12-08T07:51:46.026894Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67k6x7jqvtyk','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:46.022514Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.029212Z','2026-12-08T07:51:46.029212Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa67s76w45sm7p','RiskObjection','Remember that Vega now leads the Zeta trial too.','doc_92f8ceadc40bdc5c','doc_92f8ceadc40bdc5c:c1','current','[]','{}','2026-12-08T07:51:46.000000Z','never',NULL,NULL,'2026-12-08T07:51:46.000000Z','2026-12-08T07:51:46.215124Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:46.223007Z','2026-12-08T07:51:46.223007Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9aa67jar66t40wp','Apollo','thing','subject','ent_01m9aa67jd6m74akft','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jb97128jhe','Orion','thing','subject','ent_01m9aa67jhcxympe1t','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jb97128jhe','Apollo','thing','about','ent_01m9aa67jd6m74akft','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jb0b4v6h5k','local/apollo-budget.md',NULL,'context','ent_01m9aa67jd6m74akft','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9aa67jrtfepw6n4','Apollo','thing','subject','ent_01m9aa67jd6m74akft','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jrtfepw6n4','local/apollo-kickoff.md',NULL,'context','ent_01m9aa67js4x72871f','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa67jrc1hq3v6a','Vega','thing','subject','ent_01m9aa67jwcsxbvxxj','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jrc1hq3v6a','Apollo','thing','about','ent_01m9aa67jd6m74akft','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jrc1hq3v6a','local/apollo-kickoff.md',NULL,'context','ent_01m9aa67js4x72871f','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa67jremzryjwy','March','thing','subject','ent_01m9aa67jz3f1v8vyv','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67jremzryjwy','local/apollo-kickoff.md',NULL,'context','ent_01m9aa67js4x72871f','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa67k6qmmrj6tg','Zeta','thing','subject','ent_01m9aa67k79ek9ja0t','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67k6x7jqvtyk','Lyra','thing','subject','ent_01m9aa67kbgp69w0jc','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67k6x7jqvtyk','Zeta','thing','about','ent_01m9aa67k79ek9ja0t','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67k6x7jqvtyk','Zeta','thing','about','ent_01m9aa67k79ek9ja0t','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67s76w45sm7p','Remember','thing','subject','ent_01m9aa67s8z7vsazty','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67s76w45sm7p','Vega','thing','about','ent_01m9aa67jwcsxbvxxj','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa67s76w45sm7p','Zeta','thing','about','ent_01m9aa67k79ek9ja0t','store_name',1.0,NULL);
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
INSERT INTO "passages" VALUES('doc_92f8ceadc40bdc5c',1,0,48,NULL,NULL);
CREATE TABLE quotes (
    fact_id text not null, document_id text not null, passage_n integer not null, start integer not null,
    "end" integer not null, text text not null, speaker text, said_at text, section text, attrs text, text_hash text
);
INSERT INTO "quotes" VALUES('fact_01m9aa67jar66t40wp','doc_103950f71fb5232c',1,0,23,'--- --- # Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'1046874133403c99dc1615eb883c5621c30aee2b6e05eabfa78aa7030bc04d83');
INSERT INTO "quotes" VALUES('fact_01m9aa67jb97128jhe','doc_103950f71fb5232c',2,25,55,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9aa67jb0b4v6h5k','doc_103950f71fb5232c',3,56,83,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9aa67jrtfepw6n4','doc_beadf07aaca6acee',1,0,24,'--- --- # Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'6022077d57bc1a2728345f330761a12dd53fb5d022a040a6e8d40c5480148b3f');
INSERT INTO "quotes" VALUES('fact_01m9aa67jrc1hq3v6a','doc_beadf07aaca6acee',2,26,55,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9aa67jremzryjwy','doc_beadf07aaca6acee',3,56,81,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9aa67k6qmmrj6tg','doc_aa2d8b2a9ba9a6ba',1,0,20,'--- --- # Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'c6c4baea17ce8788e5243432d5a0f0dafd760edc3f82ea94dcba6baf532260db');
INSERT INTO "quotes" VALUES('fact_01m9aa67k6x7jqvtyk','doc_aa2d8b2a9ba9a6ba',2,22,69,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
INSERT INTO "quotes" VALUES('fact_01m9aa67s76w45sm7p','doc_92f8ceadc40bdc5c',1,0,48,'Remember that Vega now leads the Zeta trial too.',NULL,'2026-12-08T07:51:46.000000Z',NULL,NULL,'dce9e9e8499e120b2f6d722c20e637e888fa628456245859b290810dea17286b');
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
