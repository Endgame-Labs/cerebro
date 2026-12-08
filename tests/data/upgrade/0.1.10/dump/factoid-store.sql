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
CREATE TABLE documents (
    id text primary key, class text not null, uri text, title text, source_datetime text, metadata text,
    text text not null, content_hash text, ingested_at text not null
);
INSERT INTO "documents" VALUES('doc_103950f71fb5232c','ProseDocument','cerebro:local/local%2Fapollo-budget.md','apollo budget','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-budget.md"]]}','# Apollo budget

Orion holds the Apollo budget. The budget is under review.','e57a2d8ebb8d348d8e913d9e1aec07aaa175554bba45a2dbef7fdb56823ab3ff','2026-12-08T07:51:59.648183Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','f6b8d3404cbd93b1a07a84241fc5b198b7a867f417f2d2d6cc0e93bb76c4422d','2026-12-08T07:51:59.702980Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','bd0b51a71f5da716031e155b625b722793e5247147a4b1e9b61653b460ff6c7d','2026-12-08T07:51:59.750418Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9aa6mxfwwkk7h7m','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T07:51:59.663094Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6mxz1vyctgp2','Entity','thing','Orion','[]','{}','2026-12-08T07:51:59.679305Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6mz7v8gsx9z2','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T07:51:59.720037Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6mzm9h5v4x49','Entity','thing','Vega','[]','{}','2026-12-08T07:51:59.732721Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6mzrqrnem5ww','Entity','thing','March','[]','{}','2026-12-08T07:51:59.736053Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6n08fsgzm3ga','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T07:51:59.753010Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9aa6n0p89mjq4hs','Entity','thing','Lyra','[]','{}','2026-12-08T07:51:59.766544Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9aa6mxfwwkk7h7m');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9aa6mz7v8gsx9z2');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9aa6n08fsgzm3ga');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T07:51:59.650262Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T07:51:59.663165Z','entity.created','ent_01m9aa6mxfwwkk7h7m','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T07:51:59.667563Z','entity.aliased','ent_01m9aa6mxfwwkk7h7m','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T07:51:59.676227Z','fact.added','fact_01m9aa6mxd2kz0c839','{"text": "# Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T07:51:59.676256Z','entity.linked','ent_01m9aa6mxfwwkk7h7m','{"fact": "fact_01m9aa6mxd2kz0c839", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T07:51:59.679341Z','entity.created','ent_01m9aa6mxz1vyctgp2','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T07:51:59.681115Z','fact.added','fact_01m9aa6mxdm8tmhzge','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T07:51:59.681137Z','entity.linked','ent_01m9aa6mxz1vyctgp2','{"fact": "fact_01m9aa6mxdm8tmhzge", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T07:51:59.681150Z','entity.linked','ent_01m9aa6mxfwwkk7h7m','{"fact": "fact_01m9aa6mxdm8tmhzge", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T07:51:59.683734Z','fact.added','fact_01m9aa6mxd040d0qjy','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T07:51:59.683753Z','entity.linked','ent_01m9aa6mxfwwkk7h7m','{"fact": "fact_01m9aa6mxd040d0qjy", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T07:51:59.693022Z','fact.updated','fact_01m9aa6mxd2kz0c839','{"status": "current"}');
INSERT INTO "events" VALUES(13,'2026-12-08T07:51:59.693676Z','fact.updated','fact_01m9aa6mxdm8tmhzge','{"status": "current"}');
INSERT INTO "events" VALUES(14,'2026-12-08T07:51:59.698540Z','fact.updated','fact_01m9aa6mxd040d0qjy','{"status": "current"}');
INSERT INTO "events" VALUES(15,'2026-12-08T07:51:59.703019Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(16,'2026-12-08T07:51:59.720084Z','entity.created','ent_01m9aa6mz7v8gsx9z2','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(17,'2026-12-08T07:51:59.731374Z','fact.added','fact_01m9aa6mz5cvekshkj','{"text": "# Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(18,'2026-12-08T07:51:59.731393Z','entity.linked','ent_01m9aa6mxfwwkk7h7m','{"fact": "fact_01m9aa6mz5cvekshkj", "method": "store_name"}');
INSERT INTO "events" VALUES(19,'2026-12-08T07:51:59.731404Z','entity.linked','ent_01m9aa6mz7v8gsx9z2','{"fact": "fact_01m9aa6mz5cvekshkj", "method": "context"}');
INSERT INTO "events" VALUES(20,'2026-12-08T07:51:59.732751Z','entity.created','ent_01m9aa6mzm9h5v4x49','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(21,'2026-12-08T07:51:59.734594Z','fact.added','fact_01m9aa6mz521944wes','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(22,'2026-12-08T07:51:59.734614Z','entity.linked','ent_01m9aa6mzm9h5v4x49','{"fact": "fact_01m9aa6mz521944wes", "method": "created"}');
INSERT INTO "events" VALUES(23,'2026-12-08T07:51:59.734625Z','entity.linked','ent_01m9aa6mxfwwkk7h7m','{"fact": "fact_01m9aa6mz521944wes", "method": "document_name"}');
INSERT INTO "events" VALUES(24,'2026-12-08T07:51:59.734633Z','entity.linked','ent_01m9aa6mz7v8gsx9z2','{"fact": "fact_01m9aa6mz521944wes", "method": "context"}');
INSERT INTO "events" VALUES(25,'2026-12-08T07:51:59.736083Z','entity.created','ent_01m9aa6mzrqrnem5ww','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(26,'2026-12-08T07:51:59.737669Z','fact.added','fact_01m9aa6mz5yjpbqd5a','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(27,'2026-12-08T07:51:59.737686Z','entity.linked','ent_01m9aa6mzrqrnem5ww','{"fact": "fact_01m9aa6mz5yjpbqd5a", "method": "created"}');
INSERT INTO "events" VALUES(28,'2026-12-08T07:51:59.737698Z','entity.linked','ent_01m9aa6mz7v8gsx9z2','{"fact": "fact_01m9aa6mz5yjpbqd5a", "method": "context"}');
INSERT INTO "events" VALUES(29,'2026-12-08T07:51:59.746284Z','fact.updated','fact_01m9aa6mz5cvekshkj','{"status": "current"}');
INSERT INTO "events" VALUES(30,'2026-12-08T07:51:59.747041Z','fact.updated','fact_01m9aa6mz521944wes','{"status": "current"}');
INSERT INTO "events" VALUES(31,'2026-12-08T07:51:59.747645Z','fact.updated','fact_01m9aa6mz5yjpbqd5a','{"status": "current"}');
INSERT INTO "events" VALUES(32,'2026-12-08T07:51:59.750453Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(33,'2026-12-08T07:51:59.753049Z','entity.created','ent_01m9aa6n08fsgzm3ga','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(34,'2026-12-08T07:51:59.756208Z','entity.aliased','ent_01m9aa6n08fsgzm3ga','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(35,'2026-12-08T07:51:59.758168Z','fact.added','fact_01m9aa6n07xdpzzekm','{"text": "# Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(36,'2026-12-08T07:51:59.758190Z','entity.linked','ent_01m9aa6n08fsgzm3ga','{"fact": "fact_01m9aa6n07xdpzzekm", "method": "decision"}');
INSERT INTO "events" VALUES(37,'2026-12-08T07:51:59.766576Z','entity.created','ent_01m9aa6n0p89mjq4hs','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T07:51:59.768597Z','fact.added','fact_01m9aa6n07pptsrw4h','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(39,'2026-12-08T07:51:59.768614Z','entity.linked','ent_01m9aa6n0p89mjq4hs','{"fact": "fact_01m9aa6n07pptsrw4h", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T07:51:59.768624Z','entity.linked','ent_01m9aa6n08fsgzm3ga','{"fact": "fact_01m9aa6n07pptsrw4h", "method": "document_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T07:51:59.768633Z','entity.linked','ent_01m9aa6n08fsgzm3ga','{"fact": "fact_01m9aa6n07pptsrw4h", "method": "document_name"}');
INSERT INTO "events" VALUES(42,'2026-12-08T07:51:59.771137Z','fact.updated','fact_01m9aa6n07xdpzzekm','{"status": "current"}');
INSERT INTO "events" VALUES(43,'2026-12-08T07:51:59.771614Z','fact.updated','fact_01m9aa6n07pptsrw4h','{"status": "current"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9aa6mxd2kz0c839','RiskObjection','# Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.661157Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.675533Z','2026-12-08T07:51:59.692982Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6mxdm8tmhzge','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.661205Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.680991Z','2026-12-08T07:51:59.693651Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6mxd040d0qjy','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.661224Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.683646Z','2026-12-08T07:51:59.698509Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6mz5cvekshkj','RiskObjection','# Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.717727Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.731278Z','2026-12-08T07:51:59.746253Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6mz521944wes','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.717748Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.734501Z','2026-12-08T07:51:59.747011Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6mz5yjpbqd5a','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.717764Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.737571Z','2026-12-08T07:51:59.747622Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6n07xdpzzekm','RiskObjection','# Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.751948Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.758055Z','2026-12-08T07:51:59.771110Z',0);
INSERT INTO "facts" VALUES('fact_01m9aa6n07pptsrw4h','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:51:59.751973Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:51:59.768506Z','2026-12-08T07:51:59.771593Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9aa6mxd2kz0c839','Apollo','thing','subject','ent_01m9aa6mxfwwkk7h7m','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mxdm8tmhzge','Orion','thing','subject','ent_01m9aa6mxz1vyctgp2','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mxdm8tmhzge','Apollo','thing','about','ent_01m9aa6mxfwwkk7h7m','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mxd040d0qjy','local/apollo-budget.md',NULL,'context','ent_01m9aa6mxfwwkk7h7m','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9aa6mz5cvekshkj','Apollo','thing','subject','ent_01m9aa6mxfwwkk7h7m','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mz5cvekshkj','local/apollo-kickoff.md',NULL,'context','ent_01m9aa6mz7v8gsx9z2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa6mz521944wes','Vega','thing','subject','ent_01m9aa6mzm9h5v4x49','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mz521944wes','Apollo','thing','about','ent_01m9aa6mxfwwkk7h7m','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mz521944wes','local/apollo-kickoff.md',NULL,'context','ent_01m9aa6mz7v8gsx9z2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa6mz5yjpbqd5a','March','thing','subject','ent_01m9aa6mzrqrnem5ww','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6mz5yjpbqd5a','local/apollo-kickoff.md',NULL,'context','ent_01m9aa6mz7v8gsx9z2','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9aa6n07xdpzzekm','Zeta','thing','subject','ent_01m9aa6n08fsgzm3ga','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6n07pptsrw4h','Lyra','thing','subject','ent_01m9aa6n0p89mjq4hs','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6n07pptsrw4h','Zeta','thing','about','ent_01m9aa6n08fsgzm3ga','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9aa6n07pptsrw4h','Zeta','thing','about','ent_01m9aa6n08fsgzm3ga','document_name',1.0,NULL);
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
CREATE TABLE quotes (
    fact_id text not null, document_id text not null, passage_n integer not null, start integer not null,
    "end" integer not null, text text not null, speaker text, said_at text, section text, attrs text, text_hash text
);
INSERT INTO "quotes" VALUES('fact_01m9aa6mxd2kz0c839','doc_103950f71fb5232c',1,0,15,'# Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'a2741463dab1ea107e71c2c50a8cded82d4d611f38803a5433addf3573e09b50');
INSERT INTO "quotes" VALUES('fact_01m9aa6mxdm8tmhzge','doc_103950f71fb5232c',2,17,47,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9aa6mxd040d0qjy','doc_103950f71fb5232c',3,48,75,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9aa6mz5cvekshkj','doc_beadf07aaca6acee',1,0,16,'# Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'59f61e4c4f86383850d50df2a28318581fa1b429dee1d15b38ecfe5fbe8dfcfa');
INSERT INTO "quotes" VALUES('fact_01m9aa6mz521944wes','doc_beadf07aaca6acee',2,18,47,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9aa6mz5yjpbqd5a','doc_beadf07aaca6acee',3,48,73,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9aa6n07xdpzzekm','doc_aa2d8b2a9ba9a6ba',1,0,12,'# Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'86babd242cde0594f31135e5e6a4500825c309c7b467266c06fbad56c6c2f9c3');
INSERT INTO "quotes" VALUES('fact_01m9aa6n07pptsrw4h','doc_aa2d8b2a9ba9a6ba',2,14,61,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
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
INSERT INTO "sqlite_sequence" VALUES('events',43);
COMMIT;
