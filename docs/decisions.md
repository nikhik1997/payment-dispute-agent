# Decision log

**1. A human makes every decision.** Paying or denying wrongly harms a real person, and compliance
needs a named decision-maker. The database itself refuses a paid or denied dispute with no reviewer.
*Cost:* no fully automatic cases. Revisit once there is a track record of reviewer agreement.

**2. The agent has no tool that moves money.** A prompt can be talked round; a missing tool cannot.
*Cost:* none for this scope.

**3. Tools take no ids from the model.** Each toolbox is fixed to one dispute, so the agent cannot
read another customer's data even if a customer's message tells it to.
*Cost:* the agent cannot follow a lead into a different transaction by itself.

**4. Rules run in code, after the model.** They can only make an outcome more cautious.
*Cost:* rules live both in the prompt, as guidance, and in code, as enforcement.

**5. No agent framework.** The loop is about 50 lines, easy to read, test and explain.
*Cost:* we write our own step limit and logging. Revisit if we need parallel or long-running agents.

**6. An offline stand-in model.** Tests run free, fast and the same way every time.
*Cost:* it says nothing about AI quality, so real evals are a separate run.

**7. Python everywhere.** One language to install, test and explain. The bank is still a separate
service behind `bank-openapi.json`, so a real one could replace it without touching the agent.
*Cost:* the mock does not show integration across languages.

**8. SQLite first, Postgres later.** Nothing to install for the first run. All SQL is in
`store.py`, so there is one file to change.
