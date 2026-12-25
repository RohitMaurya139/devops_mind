
A: Start new session

We are continuing development of DevOpsMind.

Before doing anything, read these project files:

1. AGENTS.md
2. PROJECT_CONTEXT.md
3. IMPLEMENTATION_PLAN.md
4. CURRENT_STATUS.md
5. TODO.md
6. DECISIONS.md
7. DEVELOPMENT_LOG.md

Your responsibilities:

1. Understand the existing project architecture and current implementation.
2. Inspect the actual codebase to verify what has been implemented.
3. Compare the codebase against the implementation plan.
4. Identify completed, partially completed, pending and broken features.
5. Identify the exact next task from CURRENT_STATUS.md and TODO.md.
6. Check whether there are any blockers or dependencies.

Important rules:

- Do not recreate existing functionality.
- Do not modify working features unnecessarily.
- Do not start a different phase without completing or discussing the current one.
- Do not make major architectural changes without my approval.
- Do not assume documentation is accurate if the actual code contradicts it.
- Do not start implementation until you have explained the current project status and proposed next task.

First, give me a concise development status report and tell me what we should build next.



B: End the session
We are ending this DevOpsMind development session.

Before finishing, update the project documentation based on the actual changes made in this session.

Update the following files:

1. CURRENT_STATUS.md
   - Current development phase
   - Features completed
   - Features partially completed
   - Features not yet implemented
   - Current working state
   - Exact next task to implement

2. DEVELOPMENT_LOG.md
   - Session date
   - Tasks attempted
   - Files created, modified or deleted
   - Features implemented
   - Tests executed and their results
   - Errors encountered and how they were resolved

3. TODO.md
   - Mark completed tasks
   - Add newly discovered tasks and bugs
   - Keep pending tasks organized by priority

4. DECISIONS.md
   - Record any new architectural or technical decisions
   - Explain the reason for each decision

5. IMPLEMENTATION_PLAN.md
   - Update phase progress if necessary
   - Do not change the overall roadmap without approval

Important:

- Verify the actual code before marking anything complete.
- Do not mark untested functionality as working.
- Clearly mention unresolved bugs and blockers.
- Do not remove historical development records.
- Do not invent progress.
- Preserve all existing project decisions.

At the end, provide a short handover report containing:

1. What we completed today.
2. What is currently working.
3. What is still incomplete.
4. Any blockers.
5. The exact next task for the next session.
6. The exact prompt I should use to continue development in a new chat.

Do not start another development task. Only update documentation and provide the handover report.