# Migration safety: `zh migrations`

A migration runs once, against production data, usually while the
previous release is still serving traffic. Most migration damage
is visible statically, before anything runs: a drop loses data
and breaks the old code still reading it, a rename breaks the old
code querying the old name, a non-nullable column without a
default fails or locks on existing rows, a narrowed column
truncates, a plain index build locks writes on a large table.

`zh migrations` grades those shapes as text. It is **static
only**: zh never connects to a database, never runs a migration,
and never reads a connection string. Table sizes, row counts and
provider editions are exactly what it cannot know - that is why
risky shapes warn and destructive shapes can be acknowledged
with a stated reason instead of pretending to a verdict zh
cannot prove.

## Opting in

Opt-in, default off, so existing adopters are never surprised:

```json
{
  "migrations": { "enabled": true }
}
```

With `migrations.enabled` true the gate runs in `zh pr`.
Running `zh migrations` directly always grades, opted in or not.
A malformed block (unknown key, non-boolean `enabled`) fails
named, so a typo cannot silently disable the gate. When no
`Migrations/*.cs` or `Migrations/*.sql` exists, the gate skips
and states its position - never a silent pass.

## What is read

- `Migrations/*.cs`: the `Up` method only. `Down` is never
  graded - dropping in `Down` what `Up` created is the rollback
  working as designed. The generated companions
  (`*.Designer.cs`, `*ModelSnapshot.cs`) describe the model and
  run no operations, so they are not graded.
- `Migrations/*.sql`: raw SQL scripts kept with the migrations.
- Production `.cs` outside `Migrations/` and test trees, for
  `EnsureCreated`/`EnsureDeleted` only.

## Fails: destructive shapes

These fail at `file:line` unless the file carries an
acknowledgement (below):

| Shape | Why |
|---|---|
| `DropTable`, `DropColumn`, `DropIndex`, `DropPrimaryKey`, `DropForeignKey`, `DropUniqueConstraint`, `DropCheckConstraint`, `DropSequence` | Data or guarantee loss; the previous release may still depend on it |
| `RenameTable`, `RenameColumn`, `RenameIndex` | The previous release still uses the old name during rollout |
| `AddColumn` with `nullable: false` and no `defaultValue`/`defaultValueSql` | Fails or locks on existing rows |
| `AlterColumn` narrowing: `maxLength` or `char(n)` length shrinks, or `oldNullable: true` becomes `nullable: false` | Truncates values, or fails on existing NULLs |
| Raw `Sql()` / `.sql` with `DROP ...`, `TRUNCATE TABLE`, `sp_rename`, `ALTER TABLE ... DROP`, or `DELETE` without `WHERE` | The same damage, hidden in a string |
| `EnsureDeleted` in production code | Drops the whole database |

## Warns: risky shapes

These warn at `file:line`; a human who knows the table size
decides:

- `CreateIndex` with no online/concurrent marker. EF Core has
  no online option for SQL Server - the online build is raw
  SQL: `CREATE INDEX ... WITH (ONLINE = ON)` (Enterprise
  edition; resumable indexes are the newer option). On
  Postgres it is `CREATE INDEX CONCURRENTLY`, which cannot run
  inside a transaction block, so the migration must opt out of
  the transaction. A plain build on a small table is fine;
  state that in the ack or the PR.
- Raw `Sql()` that is not destructive: unreviewed by the model,
  so idempotency, locking and rollback are checked by hand.
- `DeleteData` / `UpdateData`: bulk data work inside a schema
  migration locks and is hard to roll back. Batch large
  backfills outside the schema change.
- `AddForeignKey` / `AddPrimaryKey`: validation scan, rewrite
  and lock on large tables.
- `AlterColumn` that does not narrow: still a rewrite/lock
  candidate on large tables.
- `AddColumn<T>` for a non-nullable `T` declaring neither
  `nullable` nor a default.
- `EnsureCreated` in production code: it creates the schema
  with no migrations history table, so the first real migration
  collides with the schema it made. Test and throwaway code is
  not graded.

## Acknowledging a destructive change

Some drops are correct: the column has been unread for two
releases, the table is empty by design, the rename ships with a
stop-the-world deploy. Say so in the file:

```csharp
// zh-migration-ack: LegacyCode unread since 2.4, expand phase
// shipped in 2.5; contract drop is this migration.
migrationBuilder.DropColumn(name: "LegacyCode", table: "Orders");
```

The ack is per file and the reason is required - an ack with no
reason fails named. Acknowledged findings stay visible as
warnings carrying the reason, so the decision is reviewed, not
buried. In `.sql` files the same comment works (`-- zh-migration-ack: ...`).

## The position: expand-contract

The safe sequence for a breaking schema change is three
releases, not one migration:

1. **Expand**: add the new shape beside the old (nullable
   column, new table, dual-write). Old and new code both work.
2. **Backfill**: move data in batches, outside the schema
   migration, with row counts stated. Verify counts before
   constraining.
3. **Contract**: once no running release reads the old shape,
   drop or constrain it - that migration carries the ack naming
   the releases that prove it safe.

Index builds follow the same thinking: online/concurrent where
the provider and edition allow it, plain only with the table
size stated. Backfills are batched jobs with progress and a
resume point, never one unbounded `UPDATE` inside a migration.

## Limits, stated plainly

- Text grading, not execution: an operation built dynamically,
  a helper wrapping `migrationBuilder`, or SQL assembled from
  fragments is invisible here.
- No table sizes: every lock warning is a question for the
  human who knows the data, not a verdict.
- Provider differences (SQL Server online edition limits,
  Postgres concurrent-index transaction rules, MySQL instant
  DDL) are named in the warning; zh does not know your provider
  or edition and does not guess.
- A migration that has already shipped is history: grading it
  again reports the finding, and the fix is a new migration,
  never an edit to the shipped one.

In `--diff`/`--staged` mode a failure on untouched files is
reported as pre-existing debt, like the other whole-repo gates;
a relevant changed file keeps it blocking.
