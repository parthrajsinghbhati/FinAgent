# Architecture and diagrams

Vercel serves Next.js search and analysis. The financial views read SEC Company Facts and Submissions, while Risk reads the public price feed refreshed by GitHub Actions. The U.S. investigation worker runs with FastAPI on Render and persists evidence, reports, and LangGraph checkpoints in Neon. Clerk authenticates private requests.

![System architecture](diagrams/system.png)

LangGraph plans the investigation, retrieves facts and SEC filing passages from pinned sources, verifies facts against their original observation, and retries narrowly when evidence is missing. Groq can propose narrative claims. Jev can score their support and relevance. Verified financial findings and supported excerpts keep their original citations.

![Investigation workflow](diagrams/investigation.png)

The company pages track fiscal periods, distinguish reported values from assumptions, and calculate ratios, DCF, and historical price risk.

![Financial analysis](diagrams/financial-analysis.png)

PostgreSQL stores immutable fact revisions, hashed filing narratives, searchable passages, and owner-scoped reports.

![Database model](diagrams/data-model.png)
