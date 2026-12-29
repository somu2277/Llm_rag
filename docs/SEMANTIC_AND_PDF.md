# VaultSearch v0.4: Semantic retrieval and PDF intelligence

## Local setup
The base application remains usable without a text-embedding checkpoint. Install base dependencies with Setup-Windows.cmd (or pip install -r requirements.txt). To enable **optional offline semantic retrieval**, run Setup-Semantic-Windows.cmd while the app is stopped. It installs the local CPU runtime and explicitly downloads two approved files from the pinned upstream revision. SHA-256 checks reject mismatched assets. The app never downloads models at runtime. Start VaultSearch after setup; it builds a dense vector index for all active documents, including documents you previously uploaded.

The encoder is the small quantized **sentence-transformers/all-MiniLM-L6-v2** checkpoint with 384-dimensional sentence embeddings, not a generative LLM. It uses CPU ONNX inference, mean pooling and unit normalization. The approved upstream revision is 1110a243fdf4706b3f48f1d95db1a4f5529b4d41. Upstream model: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 (Apache 2.0). Its weights are not committed to this repository. Set VAULT_SEMANTIC_MODEL to the approved model directory for offline or managed installations. The supplied quantized checkpoint is designed for AVX2-capable CPUs; if unavailable or incompatible, lexical retrieval remains functional. Install verified model and dependencies in an approved artifact store before deploying to an isolated server.

## Search behavior
BM25 and sparse Qdrant results are fused with optional dense Qdrant candidates. All candidates are restricted to currently active document versions and authorized groups in SQLite, then checked again before returning evidence. Exact lexical support still drives confirmed answers. A high-similarity paraphrase without sufficient exact support is shown as **Related source passages**, not as a verified answer. Similarity is relevance, not truth or answer confidence. Existing spelling correction and related-question suggestions remain. Query words are highlighted in source text without changing the citation or redirecting the user.

The search workspace indicates whether the local embedding index is available. To rebuild the derived sparse and dense vectors, stop the application and run:
```
python -m backend.app.cli rebuild-vectors
```
Both indexes are local and contain confidential derived information; protect the data directory. Stale or missing semantic points can be reconciled after restart.

## Smart PDF analysis
- Newly indexed PDF text continues to use exact page locators. Ruled tables are detected by pdfplumber and formatted into header-labeled rows with Page/Table/Row citations. Generic column labels are used when the first row is ambiguous. Missing cells are not invented. Image-only, merged-cell, borderless and complex tables may need manual review.
- The **Analyze** action on a search source or library item displays extractive source excerpts and detected PDF tables in a dialog. Summary passages are ranked from existing source text, never generated.
- The **Compare documents** action in the library accepts two or three authorized documents and an explicit question. It shows each document's exact/related evidence separately, never inventing a difference or pretending a missing answer exists.
- Existing older PDFs can be analyzed on demand. To add newly extractable table rows into search, re-upload the same original using its existing stable source key and correct access groups; a new index version is created when extracted chunks differ.

## Important hosted deployment boundary
This branch preserves the currently deployed Render demo configuration. Semantic dependencies and model files are optional and not required by base requirements. Do not enable the CPU model on a resource-limited instance until memory/latency are measured. A free ephemeral deployment can lose uploaded documents and accounts on redeploy; no automatic migration, data retention, or production rollout is included in this branch. Keep the live service unchanged until the owner approves a deployment and data preservation plan.

## Reference documentation
- https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
- https://qdrant.tech/documentation/search/hybrid-queries/
- https://github.com/jsvine/pdfplumber
