# Runbook: Node.js API HTTP 500 — Database Connection Timeout (MongoDB & PostgreSQL)

**Service Scope:** `orders-api`, `billing-api` (SYNTHETIC SAMPLE RUNBOOK)
**Symptoms:** HTTP 500 responses accompanied by `MongooseServerSelectionError`, `MongoNetworkTimeoutError`, `MongoServerSelectionError`, or `pg-pool timeout exceeded when trying to connect`.

## Immediate Read-Only Triage Steps

1. **Check recent deployments:** Compare timestamp of first `500` error against the latest commit/config rollout. Watch specifically for changes to `maxPoolSize`, `serverSelectionTimeoutMS`, `connectionTimeoutMillis`, VPC/security group rules, or connection string env vars (do **not** print raw DSNs).
2. **Verify pool saturation:** Look for `pool_active == pool_max`, growing `waiting_queue`, or slow queries holding connections open longer than request timeout.
3. **Check database reachability & health:** Run an allowlisted health check (`/healthz`) and inspect database CPU, memory, open connection count, and replication lag.
4. **Distinguish network vs saturation:**
   - Network/firewall issue: zero active connections established, `ENETUNREACH` or immediate `serverSelectionTimeoutMS` after config change.
   - Pool exhaustion: `pool_active == pool_max` with rising `waiting_queue` and slow transactions.

## Safe Mitigation Options (Require Human Approval Before Executing)

- Roll back the offending deployment if error onset tightly correlates with a rollout changing pool/timeout/network config.
- Tune `maxPoolSize` conservatively based on database connection limits and replica count (do not blindly raise past DB `max_connections`).
- Add missing indexes or shorten long-running queries holding pool connections.

## Confidence Guidance

Do **not** claim root cause is confirmed from logs alone. Label conclusions as *likely* or *possible* until DB metrics, network rules, and exact deployment diff are verified.
