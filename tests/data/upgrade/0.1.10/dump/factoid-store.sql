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

Orion holds the Apollo budget. The budget is under review.','e57a2d8ebb8d348d8e913d9e1aec07aaa175554bba45a2dbef7fdb56823ab3ff','2026-12-08T07:26:40.678618Z');
INSERT INTO "documents" VALUES('doc_beadf07aaca6acee','ProseDocument','cerebro:local/local%2Fapollo-kickoff.md','apollo kickoff','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/apollo-kickoff.md"]]}','# Apollo kickoff

Vega leads the Apollo review. The review ends in March.','f6b8d3404cbd93b1a07a84241fc5b198b7a867f417f2d2d6cc0e93bb76c4422d','2026-12-08T07:26:40.701958Z');
INSERT INTO "documents" VALUES('doc_aa2d8b2a9ba9a6ba','ProseDocument','cerebro:local/local%2Fzeta-intro.md','zeta intro','2026-12-08T00:00:00.000000Z','{"source_datetime": "2026-12-08T00:00:00Z", "keys": [["file", "local/zeta-intro.md"]]}','# Zeta intro

Lyra met the Zeta team. Zeta asked for a trial.','bd0b51a71f5da716031e155b625b722793e5247147a4b1e9b61653b460ff6c7d','2026-12-08T07:26:40.721088Z');
CREATE TABLE entities (
    id text primary key, class text not null, kind text, name text not null, aliases text not null default '[]',
    props text not null default '{}', created_at text not null, merged_into text
);
INSERT INTO "entities" VALUES('ent_01m9a8r9hexc28sy47','Entity',NULL,'local/apollo-budget.md','["Apollo"]','{}','2026-12-08T07:26:40.686881Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9hn76s0wy44','Entity','thing','Orion','[]','{}','2026-12-08T07:26:40.693219Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9j1jstabq6c','Entity',NULL,'local/apollo-kickoff.md','[]','{}','2026-12-08T07:26:40.705708Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9j6y9n2nmn8','Entity','thing','Vega','[]','{}','2026-12-08T07:26:40.710622Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9j9c9vv9nan','Entity','thing','March','[]','{}','2026-12-08T07:26:40.713771Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9jkzm3v1v1y','Entity',NULL,'local/zeta-intro.md','["Zeta"]','{}','2026-12-08T07:26:40.723484Z',NULL);
INSERT INTO "entities" VALUES('ent_01m9a8r9js9qwa21d6','Entity','thing','Lyra','[]','{}','2026-12-08T07:26:40.729092Z',NULL);
CREATE TABLE entity_keys (
    key text not null, value text not null, entity_id text not null, primary key (key, value)
);
INSERT INTO "entity_keys" VALUES('file','local/apollo-budget.md','ent_01m9a8r9hexc28sy47');
INSERT INTO "entity_keys" VALUES('file','local/apollo-kickoff.md','ent_01m9a8r9j1jstabq6c');
INSERT INTO "entity_keys" VALUES('file','local/zeta-intro.md','ent_01m9a8r9jkzm3v1v1y');
CREATE TABLE events (
    seq integer primary key autoincrement, at text not null, type text not null, subject text not null,
    data text not null default '{}'
);
INSERT INTO "events" VALUES(1,'2026-12-08T07:26:40.678702Z','document.saved','doc_103950f71fb5232c','{"uri": "cerebro:local/local%2Fapollo-budget.md"}');
INSERT INTO "events" VALUES(2,'2026-12-08T07:26:40.686951Z','entity.created','ent_01m9a8r9hexc28sy47','{"name": "local/apollo-budget.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(3,'2026-12-08T07:26:40.690485Z','entity.aliased','ent_01m9a8r9hexc28sy47','{"alias": "Apollo"}');
INSERT INTO "events" VALUES(4,'2026-12-08T07:26:40.692059Z','fact.added','fact_01m9a8r9hcww09nj0h','{"text": "# Apollo budget", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(5,'2026-12-08T07:26:40.692081Z','entity.linked','ent_01m9a8r9hexc28sy47','{"fact": "fact_01m9a8r9hcww09nj0h", "method": "decision"}');
INSERT INTO "events" VALUES(6,'2026-12-08T07:26:40.693247Z','entity.created','ent_01m9a8r9hn76s0wy44','{"name": "Orion", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(7,'2026-12-08T07:26:40.695465Z','fact.added','fact_01m9a8r9hd94czsnwh','{"text": "Orion holds the Apollo budget.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(8,'2026-12-08T07:26:40.695484Z','entity.linked','ent_01m9a8r9hn76s0wy44','{"fact": "fact_01m9a8r9hd94czsnwh", "method": "created"}');
INSERT INTO "events" VALUES(9,'2026-12-08T07:26:40.695496Z','entity.linked','ent_01m9a8r9hexc28sy47','{"fact": "fact_01m9a8r9hd94czsnwh", "method": "document_name"}');
INSERT INTO "events" VALUES(10,'2026-12-08T07:26:40.697285Z','fact.added','fact_01m9a8r9hd6z91aahn','{"text": "The budget is under review.", "document": "doc_103950f71fb5232c"}');
INSERT INTO "events" VALUES(11,'2026-12-08T07:26:40.697303Z','entity.linked','ent_01m9a8r9hexc28sy47','{"fact": "fact_01m9a8r9hd6z91aahn", "method": "context"}');
INSERT INTO "events" VALUES(12,'2026-12-08T07:26:40.698460Z','fact.updated','fact_01m9a8r9hcww09nj0h','{"status": "current"}');
INSERT INTO "events" VALUES(13,'2026-12-08T07:26:40.698887Z','fact.updated','fact_01m9a8r9hd94czsnwh','{"status": "current"}');
INSERT INTO "events" VALUES(14,'2026-12-08T07:26:40.699207Z','fact.updated','fact_01m9a8r9hd6z91aahn','{"status": "current"}');
INSERT INTO "events" VALUES(15,'2026-12-08T07:26:40.701996Z','document.saved','doc_beadf07aaca6acee','{"uri": "cerebro:local/local%2Fapollo-kickoff.md"}');
INSERT INTO "events" VALUES(16,'2026-12-08T07:26:40.705750Z','entity.created','ent_01m9a8r9j1jstabq6c','{"name": "local/apollo-kickoff.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(17,'2026-12-08T07:26:40.708762Z','fact.added','fact_01m9a8r9j0yn97mpsn','{"text": "# Apollo kickoff", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(18,'2026-12-08T07:26:40.708780Z','entity.linked','ent_01m9a8r9hexc28sy47','{"fact": "fact_01m9a8r9j0yn97mpsn", "method": "store_name"}');
INSERT INTO "events" VALUES(19,'2026-12-08T07:26:40.708791Z','entity.linked','ent_01m9a8r9j1jstabq6c','{"fact": "fact_01m9a8r9j0yn97mpsn", "method": "context"}');
INSERT INTO "events" VALUES(20,'2026-12-08T07:26:40.710660Z','entity.created','ent_01m9a8r9j6y9n2nmn8','{"name": "Vega", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(21,'2026-12-08T07:26:40.712463Z','fact.added','fact_01m9a8r9j0n73ht912','{"text": "Vega leads the Apollo review.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(22,'2026-12-08T07:26:40.712482Z','entity.linked','ent_01m9a8r9j6y9n2nmn8','{"fact": "fact_01m9a8r9j0n73ht912", "method": "created"}');
INSERT INTO "events" VALUES(23,'2026-12-08T07:26:40.712493Z','entity.linked','ent_01m9a8r9hexc28sy47','{"fact": "fact_01m9a8r9j0n73ht912", "method": "document_name"}');
INSERT INTO "events" VALUES(24,'2026-12-08T07:26:40.712502Z','entity.linked','ent_01m9a8r9j1jstabq6c','{"fact": "fact_01m9a8r9j0n73ht912", "method": "context"}');
INSERT INTO "events" VALUES(25,'2026-12-08T07:26:40.713803Z','entity.created','ent_01m9a8r9j9c9vv9nan','{"name": "March", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(26,'2026-12-08T07:26:40.715721Z','fact.added','fact_01m9a8r9j0kqbxtb3z','{"text": "The review ends in March.", "document": "doc_beadf07aaca6acee"}');
INSERT INTO "events" VALUES(27,'2026-12-08T07:26:40.715742Z','entity.linked','ent_01m9a8r9j9c9vv9nan','{"fact": "fact_01m9a8r9j0kqbxtb3z", "method": "created"}');
INSERT INTO "events" VALUES(28,'2026-12-08T07:26:40.715754Z','entity.linked','ent_01m9a8r9j1jstabq6c','{"fact": "fact_01m9a8r9j0kqbxtb3z", "method": "context"}');
INSERT INTO "events" VALUES(29,'2026-12-08T07:26:40.716950Z','fact.updated','fact_01m9a8r9j0yn97mpsn','{"status": "current"}');
INSERT INTO "events" VALUES(30,'2026-12-08T07:26:40.717343Z','fact.updated','fact_01m9a8r9j0n73ht912','{"status": "current"}');
INSERT INTO "events" VALUES(31,'2026-12-08T07:26:40.718612Z','fact.updated','fact_01m9a8r9j0kqbxtb3z','{"status": "current"}');
INSERT INTO "events" VALUES(32,'2026-12-08T07:26:40.721115Z','document.saved','doc_aa2d8b2a9ba9a6ba','{"uri": "cerebro:local/local%2Fzeta-intro.md"}');
INSERT INTO "events" VALUES(33,'2026-12-08T07:26:40.723516Z','entity.created','ent_01m9a8r9jkzm3v1v1y','{"name": "local/zeta-intro.md", "cls": "Entity", "kind": null}');
INSERT INTO "events" VALUES(34,'2026-12-08T07:26:40.727019Z','entity.aliased','ent_01m9a8r9jkzm3v1v1y','{"alias": "Zeta"}');
INSERT INTO "events" VALUES(35,'2026-12-08T07:26:40.728182Z','fact.added','fact_01m9a8r9jj3hznsmcg','{"text": "# Zeta intro", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(36,'2026-12-08T07:26:40.728200Z','entity.linked','ent_01m9a8r9jkzm3v1v1y','{"fact": "fact_01m9a8r9jj3hznsmcg", "method": "decision"}');
INSERT INTO "events" VALUES(37,'2026-12-08T07:26:40.729117Z','entity.created','ent_01m9a8r9js9qwa21d6','{"name": "Lyra", "cls": "Entity", "kind": "thing"}');
INSERT INTO "events" VALUES(38,'2026-12-08T07:26:40.730622Z','fact.added','fact_01m9a8r9jjtr4fzvr1','{"text": "Lyra met the Zeta team. Zeta asked for a trial.", "document": "doc_aa2d8b2a9ba9a6ba"}');
INSERT INTO "events" VALUES(39,'2026-12-08T07:26:40.730645Z','entity.linked','ent_01m9a8r9js9qwa21d6','{"fact": "fact_01m9a8r9jjtr4fzvr1", "method": "created"}');
INSERT INTO "events" VALUES(40,'2026-12-08T07:26:40.730657Z','entity.linked','ent_01m9a8r9jkzm3v1v1y','{"fact": "fact_01m9a8r9jjtr4fzvr1", "method": "document_name"}');
INSERT INTO "events" VALUES(41,'2026-12-08T07:26:40.730667Z','entity.linked','ent_01m9a8r9jkzm3v1v1y','{"fact": "fact_01m9a8r9jjtr4fzvr1", "method": "document_name"}');
INSERT INTO "events" VALUES(42,'2026-12-08T07:26:40.731783Z','fact.updated','fact_01m9a8r9jj3hznsmcg','{"status": "current"}');
INSERT INTO "events" VALUES(43,'2026-12-08T07:26:40.732099Z','fact.updated','fact_01m9a8r9jjtr4fzvr1','{"status": "current"}');
CREATE TABLE export_cursors (
    name text primary key, seq integer not null, at text not null
);
CREATE TABLE facts (
    id text primary key, class text not null, text text not null, document_id text not null, chunk_id text,
    status text not null default 'current', traits text not null default '{}', trait_scores text not null default '{}',
    valid_from text, expires text, valid_until text, lifetime text, source_datetime text, extracted_at text not null,
    scores text not null default '{}', fingerprint text, created_at text not null, updated_at text not null
, revision integer);
INSERT INTO "facts" VALUES('fact_01m9a8r9hcww09nj0h','RiskObjection','# Apollo budget','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.685002Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.691876Z','2026-12-08T07:26:40.698427Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9hd94czsnwh','RiskObjection','Orion holds the Apollo budget.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.685042Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.695379Z','2026-12-08T07:26:40.698868Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9hd6z91aahn','RiskObjection','The budget is under review.','doc_103950f71fb5232c','doc_103950f71fb5232c:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.685060Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.697212Z','2026-12-08T07:26:40.699192Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9j0yn97mpsn','RiskObjection','# Apollo kickoff','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.704299Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.708676Z','2026-12-08T07:26:40.716928Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9j0n73ht912','RiskObjection','Vega leads the Apollo review.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.704319Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.712381Z','2026-12-08T07:26:40.717324Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9j0kqbxtb3z','RiskObjection','The review ends in March.','doc_beadf07aaca6acee','doc_beadf07aaca6acee:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.704332Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.715615Z','2026-12-08T07:26:40.718555Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9jj3hznsmcg','RiskObjection','# Zeta intro','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.722407Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.728108Z','2026-12-08T07:26:40.731762Z',0);
INSERT INTO "facts" VALUES('fact_01m9a8r9jjtr4fzvr1','RiskObjection','Lyra met the Zeta team. Zeta asked for a trial.','doc_aa2d8b2a9ba9a6ba','doc_aa2d8b2a9ba9a6ba:c1','current','[]','{}','2026-12-08T00:00:00.000000Z','never',NULL,NULL,'2026-12-08T00:00:00.000000Z','2026-12-08T07:26:40.722427Z','{"decision_floors.grounded": 0.9, "decision_floors.attribution": 0.9, "decision_floors.self_contained": 0.9, "decision_floors.atomic": 0.9, "decision_floors.useful": 0.9, "note": "nli: no nli model is set; skipped"}','00a057d634206291','2026-12-08T07:26:40.730510Z','2026-12-08T07:26:40.732084Z',0);
CREATE TABLE mentions (
    fact_id text not null, text text not null, kind text, role text not null default 'about', entity_id text,
    method text, confidence real, document_id text
);
INSERT INTO "mentions" VALUES('fact_01m9a8r9hcww09nj0h','Apollo','thing','subject','ent_01m9a8r9hexc28sy47','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9hd94czsnwh','Orion','thing','subject','ent_01m9a8r9hn76s0wy44','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9hd94czsnwh','Apollo','thing','about','ent_01m9a8r9hexc28sy47','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9hd6z91aahn','local/apollo-budget.md',NULL,'context','ent_01m9a8r9hexc28sy47','context',1.0,'doc_103950f71fb5232c');
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0yn97mpsn','Apollo','thing','subject','ent_01m9a8r9hexc28sy47','store_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0yn97mpsn','local/apollo-kickoff.md',NULL,'context','ent_01m9a8r9j1jstabq6c','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0n73ht912','Vega','thing','subject','ent_01m9a8r9j6y9n2nmn8','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0n73ht912','Apollo','thing','about','ent_01m9a8r9hexc28sy47','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0n73ht912','local/apollo-kickoff.md',NULL,'context','ent_01m9a8r9j1jstabq6c','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0kqbxtb3z','March','thing','subject','ent_01m9a8r9j9c9vv9nan','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9j0kqbxtb3z','local/apollo-kickoff.md',NULL,'context','ent_01m9a8r9j1jstabq6c','context',1.0,'doc_beadf07aaca6acee');
INSERT INTO "mentions" VALUES('fact_01m9a8r9jj3hznsmcg','Zeta','thing','subject','ent_01m9a8r9jkzm3v1v1y','decision',0.9,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9jjtr4fzvr1','Lyra','thing','subject','ent_01m9a8r9js9qwa21d6','created',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9jjtr4fzvr1','Zeta','thing','about','ent_01m9a8r9jkzm3v1v1y','document_name',1.0,NULL);
INSERT INTO "mentions" VALUES('fact_01m9a8r9jjtr4fzvr1','Zeta','thing','about','ent_01m9a8r9jkzm3v1v1y','document_name',1.0,NULL);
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
INSERT INTO "quotes" VALUES('fact_01m9a8r9hcww09nj0h','doc_103950f71fb5232c',1,0,15,'# Apollo budget',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'a2741463dab1ea107e71c2c50a8cded82d4d611f38803a5433addf3573e09b50');
INSERT INTO "quotes" VALUES('fact_01m9a8r9hd94czsnwh','doc_103950f71fb5232c',2,17,47,'Orion holds the Apollo budget.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'5b22f68987fba495369b085191c890a830804398059549cf5416371a77006988');
INSERT INTO "quotes" VALUES('fact_01m9a8r9hd6z91aahn','doc_103950f71fb5232c',3,48,75,'The budget is under review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'ffb4e3e4ff35820f430186850b8f20dc3d0e561ab8f15876536ef4c44049f1b2');
INSERT INTO "quotes" VALUES('fact_01m9a8r9j0yn97mpsn','doc_beadf07aaca6acee',1,0,16,'# Apollo kickoff',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'59f61e4c4f86383850d50df2a28318581fa1b429dee1d15b38ecfe5fbe8dfcfa');
INSERT INTO "quotes" VALUES('fact_01m9a8r9j0n73ht912','doc_beadf07aaca6acee',2,18,47,'Vega leads the Apollo review.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'9cac91765b944493a93a1f935816cd8e2bcd6c696b2d25ec17425ac053e470a5');
INSERT INTO "quotes" VALUES('fact_01m9a8r9j0kqbxtb3z','doc_beadf07aaca6acee',3,48,73,'The review ends in March.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'edd90e1ec7b95fff52431730f48149fec04f7be52874700f8827b87662a0afb5');
INSERT INTO "quotes" VALUES('fact_01m9a8r9jj3hznsmcg','doc_aa2d8b2a9ba9a6ba',1,0,12,'# Zeta intro',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'86babd242cde0594f31135e5e6a4500825c309c7b467266c06fbad56c6c2f9c3');
INSERT INTO "quotes" VALUES('fact_01m9a8r9jjtr4fzvr1','doc_aa2d8b2a9ba9a6ba',2,14,61,'Lyra met the Zeta team. Zeta asked for a trial.',NULL,'2026-12-08T00:00:00.000000Z',NULL,NULL,'f602b171aaf29fd967b7b3200dd92c9b04acfd9bae630cb5d93cffd861b59082');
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
