# Infra Review Rules (Docker, pipelines, T-SQL)

- **Dockerfile:** pinned base image tags (not `latest`), multi-stage builds, non-root `USER`, no secrets in layers or `ENV`, `.dockerignore`, `HEALTHCHECK` where useful, minimal layers.
- **Azure DevOps YAML:** secrets from variable groups/Key Vault (never inline), pinned task versions, branch policies for protected branches, approvals on production stages, build once and promote the same artifact.
- **T-SQL:** parameterized queries and stored procedure params, `SET NOCOUNT ON`, explicit column lists, `TRY...CATCH` with `XACT_ABORT ON` in transactions, sargable predicates (no functions on indexed columns), indexes for new filters, no `NOLOCK` as a fix, batched large updates/deletes.
