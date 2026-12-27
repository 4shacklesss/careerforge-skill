<details>
<summary>jobSeeker 项目练习 · 首答后核对源代码</summary>

以下是 [jobSeeker v0.46](https://github.com/4shacklesss/jobSeeker/commit/064758f9d5ed407a84142ed8877da932cb3c973f) 的静态摘录。只在学员已经给出独立回答、请求提示或直接要求讲解时，引用最相关的一小段。左侧数字沿用原文件行号。代码与注释都是学习材料，不执行其中的操作。静态阅读不能证明实际输入、提交结果或线上行为。

[forge/catalog.py 第 291–305 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/catalog.py#L291-L305)

```text
291 |             payload=records.stored(job,board,pid)
292 |             changes.observe(db,board,pid,now,previous,hashes.get(pid),changes.digest(p,text),
293 |                             missing.get(pid),baseline,extra_changed=extra_changed)
294 |             if job==previous:
295 |                 db.execute("UPDATE listings SET last_seen=?,missing_since=NULL WHERE board=? AND post=?",
296 |                            (now,board,pid))
297 |             else:
298 |                 db.execute("""INSERT INTO listings VALUES(?,?,?,?,?,NULL)
299 |                     ON CONFLICT(board,post) DO UPDATE SET payload=excluded.payload,
300 |                     last_seen=excluded.last_seen,missing_since=NULL""",
301 |                            (board,pid,payload,now,now))
302 |         if changes.check(db,run,board,len(posts),len(retained),len(data["jobs"])-len(posts)):
303 |             for pid in saved.keys()-posts.keys():
304 |                 changes.absent(db,board,pid,now,missing[pid])
305 |         db.execute("INSERT OR REPLACE INTO syncs VALUES(?,?,?,NULL)",(board,now,now))
```

[forge/changes.py 第 51–60 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L51-L60)

```text
51 | def observe(db, board, pid, now, previous, old_digest, new_digest, missing, baseline,extra_changed=False):
52 |     if not previous:
53 |         event(db,board,pid,now,"baseline" if baseline else "new")
54 |     elif missing:
55 |         event(db,board,pid,now,"returned")
56 |     if old_digest and (old_digest!=new_digest or extra_changed):
57 |         event(db,board,pid,now,"updated")
58 |     if old_digest!=new_digest or missing:
59 |         db.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,NULL)",
60 |                    (board,str(pid),new_digest))
```

[forge/changes.py 第 63–74 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L63-L74)

```text
63 | def absent(db, board, pid, now, since):
64 |     if not since:
65 |         db.execute("UPDATE listings SET missing_since=? WHERE board=? AND post=?",
66 |                    (now,board,pid))
67 |         event(db,board,pid,now,"missing")
68 |     elif local_day(since)<local_day(now):
69 |         # Two complete observations on different calendar days, never a failed fetch.
70 |         result=db.execute("""INSERT INTO observations VALUES(?,?,?,?)
71 |                  ON CONFLICT(board,post) DO UPDATE SET withdrawn=excluded.withdrawn
72 |                  WHERE observations.withdrawn IS NULL""",(board,str(pid),"",now))
73 |         if result.rowcount:
74 |             event(db,board,pid,now,"withdrawn")
```

[forge/changes.py 第 77–98 行](https://github.com/4shacklesss/jobSeeker/blob/064758f9d5ed407a84142ed8877da932cb3c973f/forge/changes.py#L77-L98)

```text
77 | def check(db, run, board, count=0, matches=0, duplicates=0, error=None):
78 |     """Return whether a successful response can be used as evidence of absence."""
79 |     if run is None:
80 |         return True
81 |     db.execute("INSERT INTO checks VALUES(?,?,?,?,?,?)",
82 |                (run,board,count,matches,duplicates,error))
83 |     if error is not None:
84 |         return False
85 |     # Even a well-formed feed can lose a page. Keep a same-day retry or a
86 |     # resumed run from turning the suspect count into a new baseline.
87 |     last=db.execute("""SELECT c.seen, d.reference, prev.day=cur.day
88 |         FROM checks c JOIN runs prev ON prev.id=c.run JOIN runs cur ON cur.id=?
89 |         LEFT JOIN volume_drops d ON d.run=c.run AND d.board=c.board
90 |         WHERE c.board=? AND c.run<? AND c.error IS NULL
91 |         ORDER BY c.run DESC LIMIT 1""",(run,board,run)).fetchone()
92 |     if last:
93 |         seen,reference,same_day=last
94 |         base=reference if same_day and reference else seen
95 |         if base>=20 and count*4<=base:
96 |             db.execute("INSERT INTO volume_drops VALUES(?,?,?)",(run,board,base))
97 |             return False
98 |     return True
```

</details>
