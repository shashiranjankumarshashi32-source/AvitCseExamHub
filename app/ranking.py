"""Rank only practice submissions. One best result per user and problem."""


def ranked(db, user_id, problem_id=None):
    scope = (
        "AND s.problem_id=?"
        if problem_id
        else "AND s.problem_id IN (SELECT problem_id FROM submissions WHERE user_id=? AND status='ACCEPTED' AND attempt_id IS NULL)"
    )
    selected = "position<=10 OR user_id=?" if problem_id else "user_id=?"
    return db.execute(
        f"""
      WITH best AS (
        SELECT s.problem_id,s.user_id,u.department,s.language,s.execution_ms,s.time_taken_sec,s.created_at,
               CASE WHEN s.time_taken_sec>0 THEN s.time_taken_sec ELSE 999999 END AS seconds,
               ROW_NUMBER() OVER (PARTITION BY s.problem_id,s.user_id ORDER BY
                 CASE WHEN s.time_taken_sec>0 THEN s.time_taken_sec ELSE 999999 END,s.execution_ms,s.created_at,s.id) AS choice
        FROM submissions s JOIN users u ON u.id=s.user_id JOIN problems p ON p.id=s.problem_id
        WHERE s.status='ACCEPTED' AND s.attempt_id IS NULL AND p.is_practice_visible=1 {scope}
      ), positions AS (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY problem_id ORDER BY seconds,execution_ms,created_at,user_id) AS position,
               COUNT(*) OVER (PARTITION BY problem_id) AS solvers
        FROM best WHERE choice=1
      )
      SELECT * FROM positions WHERE {selected} ORDER BY problem_id,position
    """,
        (problem_id or user_id, user_id),
    ).fetchall()
