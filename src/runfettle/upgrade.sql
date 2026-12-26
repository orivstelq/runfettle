CREATE TABLE rejections(
 evaluation INTEGER PRIMARY KEY REFERENCES evaluations(id),
 actor TEXT NOT NULL REFERENCES users(name), note TEXT NOT NULL, at INTEGER NOT NULL
) STRICT;
CREATE TABLE heartbeat(
 worker TEXT PRIMARY KEY, model TEXT NOT NULL, at INTEGER NOT NULL
) STRICT;
CREATE INDEX recent_runs ON runs(created DESC,id DESC);
CREATE INDEX by_state ON runs(status,created DESC,id DESC);
CREATE INDEX version_runs ON runs(version,created DESC,id DESC);
CREATE INDEX pending_reviews ON runs(deadline) WHERE status='waiting';
