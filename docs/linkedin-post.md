# LinkedIn post for the white paper

Paste the text between the lines into the box LinkedIn shows when you publish the article.

---

An AI agent wrote the code. The tests are green. What do you actually know?

That depends on who checked it, and how.

If one agent wrote both the code and the tests, both can share the same mistake. A separate evaluator agent should help, and I use one in my harness around Claude Code: one model generates, another reviews with fresh eyes. But both still read the same intent, and a review is a judgment, not a guarantee.

So I looked at two ways of checking agent-written code: running it (empirical verification) and proving things about it (formal verification). I directed an AI coding agent to build a small reference project with 12 planted bugs, then measured which checks caught which.

🔹 Tests alone caught 8 of 12 (9 with an example test I had removed as redundant)
🔹 The formal layer (proofs, plus tests generated from a checked model) also caught 8 of 12, but not the same 8
🔹 Together they caught all 12

The more useful finding: three of the four bugs my tests missed could have been caught by one short example test. Only one was a case few people would think to try. Here, formal methods mostly showed me where my tests were weak.

The paper also covers:

▪️ What Rattle, Anthropic's research-preview verified systems language, proves and what it still trusts
▪️ A small contract prover for Python and TypeScript, inspired by Rattle's design
▪️ Why "proved" means more when a separate tool checks the proof
▪️ A tiered model for deciding how much proof your code needs

My recommendation: test everything, prove the parts where a mistake is expensive, write down what you trust without proof, and keep people in charge of intent.

It is a small benchmark with planted bugs, and the paper is open about its limits. The code and results are public, so please check them. (Disclosure: the paper was drafted with Claude, which, like Rattle, is made by Anthropic.)

How does your team decide when agent-written code is safe to merge?

#AIAgents #AgenticAI #AgentSafety #FormalVerification #SoftwareTesting #OpenSource #AI

---
