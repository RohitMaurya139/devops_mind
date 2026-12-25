# Past Incident Post-Mortem — INC-2026-014 (SYNTHETIC SAMPLE)

- **Service:** `orders-api`
- **Date:** 2026-11-12
- **Symptom:** Spike in HTTP 500s (`MongoServerSelectionError`) lasting 18 minutes after a config update.
- **Confirmed Root Cause:** Environment config accidentally lowered MongoDB `maxPoolSize` to `4` per pod while peak traffic needed ~18 concurrent connections, causing queued requests to hit `serverSelectionTimeoutMS`.
- **Resolution (human-approved):** Restored `maxPoolSize` to `25`, added config validation test asserting `maxPoolSize >= 10` in staging/production, and added pool-saturation warning alert at 80%.
- **Key Lesson:** Check recent config diffs for pool limits and timeouts immediately when `waiting_queue` climbs while `pool_active == pool_max`.
