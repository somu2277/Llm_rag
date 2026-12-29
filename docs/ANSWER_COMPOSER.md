# v0.5: Evidence-grounded answer composition

VaultSearch assembles supported facts into coherent sentences and paragraphs instead of displaying a list of isolated keyword hits.

For example, if two sources say “Binary search works on sorted arrays” and “Binary search requires sorted input” and a third says “The time complexity of binary search is O(log n),” the answer composer can display:

> Binary search works on sorted arrays and requires sorted input. Its time complexity is O(log n).

Each clause retains its original evidence references. The interface includes an expandable **Show supporting passages** section, source citations, the current voice read-out, and inline highlighting.

## Pipeline
- Retrieve the full question, plus clearly separable subquestions using the same document, department, file type, access groups, and spelling settings. Allocate evidence across requested subtopics before filling remaining result slots.
- For explanatory questions, retrieve directly adjacent source sentences only when they are linked to an exact matching anchor (e.g. “It…”, “This system…”). Avoid crossing source/chunk boundaries and keep context immediately after its anchor.
- Group compatible repeated subjects, coordinate their existing predicates, and convert selected header-labeled table rows into readable factual sentences. Deduplicate equivalent wording while retaining citations. Do not combine inconsistent numeric values into one asserted answer.
- Display unanswered parts explicitly. Semantic matches that lack exact support are composed only within a separate **Related source passages** panel, not promoted to a verified answer.
- Confirm active document version and access before constructing the final answer. No generative LLM or external AI API is used.

The composer is deterministic and constrained. It cannot freely infer causes, relationships, or missing facts, or provide arbitrary fluent paraphrases without source grounding. Source warnings and limitations still apply. For evaluation, inspect both the composed answer and original passages, especially policy exceptions, numbers, and conflicting documents.
