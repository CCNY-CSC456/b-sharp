SELECT rowid, content
FROM messages
WHERE sender = 'tower' AND recipient IN ('command', 'command-READ')
ORDER BY rowid;
