# Changelog

## Unreleased

## 4.22.0 - 2026-12-17

### Added

- add `zctl zone dnssec-cleanup` (CLI and TUI `c` on the lifecycle screen):
  delete the DNSSEC signing artefacts and keys left by a retired zone; allowed
  only for quarantined, inactive, undelegated zones; closed allow-list of files,
  root-only backup with SHA-256 manifest verified before deletion, zone-name
  confirmation, dry run by default

### Changed

- the TUI quarantine now shows the dry-run plan before asking for the zone name,
  like `zctl zone quarantine`

## 4.21.0 - 2026-12-17

### Added

- TUI parity for the zone lifecycle: `F8`/`Del` retires the selected zone (same
  gates and transaction as `zctl zone retire`), `d` disables it, and `l` opens
  a "Zone lifecycle" screen with disabled and quarantined zones, restore,
  quarantine, quarantine-restore, permanent package purge, retention and the
  zone safety profile
- share one `execute_retire` sequence between the CLI and the TUI

## 4.20.0 - 2026-12-17

### Added

- add `zctl zone retire`: disable a zone after the domain was dropped, gated on
  the parent zone no longer delegating it (fail closed); allowed for
  DNSSEC-signed zones; snapshots the zone file into the optional Git history,
  then removes the zone's `zones.conf` section and `groups.yaml` entries with a
  backup of each edited file, and lists signing artefacts and secondary/he.net
  follow-ups

## 4.19.2 - 2026-12-01

### Fixed

- parse closed multi-line (parenthesised) records such as TXT/DMARC/DKIM as
  single records instead of hiding them as raw lines, so they are visible and
  can be edited or deleted; unclosed or unrecognised blocks stay untouched

## 4.19.1 - 2026-10-03

### Fixed

- show Doctor issue links in a dedicated single-column TUI view so mouse
  selection no longer includes the operational side panel
- add explicit `c` clipboard copy through OSC 52, preserving the exact URL
  without visual wrapping or adjacent text

## 4.19.0 - 2026-10-03

### Changed

- make Doctor distinguish disabled, uninitialized, ready and unsafe optional
  local Git history instead of warning whenever its directory is absent
- keep zone-history snapshots explicitly manual after successful transaction
  and BIND validation; no automatic snapshot or remote synchronization is added

### Safety

- classify broad permissions, unsafe path types, broken repositories and any
  configured Git remote as blocked without exposing repository paths or output

### Tests

- cover disabled and missing history, private remote-free repositories,
  forbidden remotes and failure-tolerant configuration discovery

## 4.18.0 - 2026-09-28

### Added

- add privacy-safe, read-only `zctl doctor` diagnostics in text and versioned
  JSON, covering required tools, BIND configuration and service state, managed
  RPZ, DNSSEC/KASP policy safety, private state directories, free space and
  rollback readiness
- add a responsive `F5 Doctor` TUI route with the same diagnostic contract
- add a headless GitHub Issue workflow that can save a private report, print a
  browser-copyable link or optionally submit through an existing authenticated
  `gh` session

### Safety

- construct public reports from an allowlist and reject addresses, environment
  paths, contact data and key- or digest-like values in a second privacy scan
- never read, store or print GitHub credentials; direct submission requires a
  full preview and the exact confirmation `WYŚLIJ` twice in the TUI
- keep reports mode `0600` in a mode-`0700` directory and fall back to a short
  Issue-template URL when the complete body would exceed a safe URL length

### Tests

- cover missing tools, inactive services, partial environments, unsafe report
  data, private atomic files, long URLs, unauthenticated GitHub CLI and explicit
  public-submission confirmation

## 4.17.0 - 2026-09-16

### Added

- add a separate critical workflow for migrating an already signed primary
  zone between inventoried named BIND KASP policies
- provide read-only source/target comparison, declaration diff, DS-impact
  classification, dry-run-first CLI commands and an inventory-backed TUI route
- persist explicit resumable phases with read-only DNSKEY, RRSIG, KASP,
  authoritative and multi-resolver DS evidence gates

### Safety

- require source and target policy names, candidate validation, commit,
  activation and full zone-name confirmation before the initial mutation
- never update registrar DS; store no DNSKEY, DS digest or resolver address in
  migration state, and prohibit rollback after target DS is observed
- distinguish source and target KSKs only by persisted key-tag/algorithm pairs;
  require target-specific evidence from every one of at least two resolvers
- route every policy change through the DS review gate, including timing-only
  changes, and fail closed on malformed or tampered migration state
- retain protected backup, atomic declaration replacement, BIND verification,
  exclusive locking and fully verified source-state rollback while preserving
  enable/disable APIs

### Tests

- cover CSK to KSK+ZSK and algorithm/DS changes, policy compatibility gates,
  every state transition, corrupt state, multi-resolver gating, rollback safety
  and privacy-safe manifests using synthetic data only

## 4.16.0 - 2026-09-14

### Added

- select named DNSSEC/KASP policies only from the discovered BIND inventory,
  with `default` retained as the simple built-in choice
- add CLI and TUI policy choosers that present the key model, algorithms,
  rollover and publication timing, safety classification and BIND compatibility
- validate the complete candidate zone declaration with the real
  `named-checkconf` before writing configuration or changing KASP state
- extend the isolated screenshot demonstrator with a synthetic named-policy
  enable plan and safety facts

### Safety

- block policies classified as `BLOCKED` or `UNKNOWN`, and require explicit
  `REVIEW` acknowledgement before a review-required policy can be selected
- preserve dry-run defaults, explicit commit and activation gates, zone-name
  confirmation, backups, atomic replacement, post-write validation, activation
  checks, audit results and rollback on failure

### Tests

- cover named-policy selection, candidate validation, compatibility gates,
  file conflicts and activation rollback, plus regressions for disabling and
  withdrawing DNSSEC from zones assigned a named policy other than `default`

## 4.15.0 - 2026-09-13

### Added

- add a privacy-safe, read-only `zctl bind capabilities` report that detects
  the installed BIND version and exposes only normalized, allowlisted
  compatibility facts in text or JSON
- evaluate every inventoried DNSSEC/KASP policy against the detected BIND
  capabilities and report compatible, review-required, blocked or unknown
  runtime compatibility separately from the policy safety classification
- evaluate KSK/CSK algorithm and DS digest compatibility from public parent
  evidence without serializing DS hashes, DNSKEY material or resolver addresses
- extend the policy CLI and TUI with a combined BIND compatibility summary and
  an explicit optional parent-DS check for one selected zone

### Tests

- verify capability detection against the real `named-checkconf` grammar and
  cover privacy-safe version output plus scrollable compact-terminal routing

### Safety

- classify BIND versions below the supported 9.20 floor as blocked and
  untested future series as requiring operator review

## 4.14.0 - 2026-09-09

### Added

- discover built-in and named BIND `dnssec-policy` definitions and zone
  assignments through a privacy-safe, read-only CLI report in text and JSON
- report allowlisted KSK/ZSK/CSK algorithms, lifetimes, NSEC3 settings,
  publication and propagation delays, signature timing, CDS/CDNSKEY and
  offline-KSK parameters without exposing private key material
- classify recommended, review-required, obsolete and unsupported policy
  configurations, including the BIND 9.20 NSEC3-iterations requirement
- add an F5 policy inventory to the DNSSEC TUI with a framed wait dialog,
  selected-zone prioritization and compact-terminal scrolling
- extend the isolated screenshot demonstrator with a synthetic policy view

### Safety

- keep ZoneCTL 4.14 policy support strictly read-only; choosing or migrating
  an active zone between KASP policies remains outside this release
- reject duplicate policy definitions, report undefined zone references and
  serialize only explicitly allowlisted public configuration fields

### Tests

- cover includes, named and built-in policies, algorithm classification,
  timing extraction, NSEC3 restrictions, malformed references, CLI JSON,
  TUI routing, compact rendering and secret exclusion

## 4.13.0 - 2026-09-07

### Added

- add a guarded production updater that downloads the latest stable GitHub
  release without requiring the `gh` client, verifies `SHA256SUMS` and Debian
  package metadata, rejects accidental downgrades and serializes executions
- provide a read-only `--check` mode and explicit stable-tag selection before
  any package installation

### Safety

- validate BIND configuration and service state immediately before and after
  installation, confirm the installed `zctl` version and print actionable
  recovery guidance without attempting an unsafe automatic downgrade

### Tests and documentation

- exercise stable-release parsing, missing assets, invalid checksums, package
  metadata mismatches, downgrade refusal, lock contention, network failure,
  package failure and pre/post-install validation through isolated fixtures
- enforce Bash syntax, ShellCheck and executable mode in CI and publish Polish
  and English operator instructions for normal and failed upgrades

## 4.12.0 - 2026-09-02

### Added

- add the validated `zonectl.audit/v1` model and a privacy-safe JSONL store
  with inter-process locking, fixed permissions, symlink protection, bounded
  reads, corruption diagnostics and explicit atomic retention
- connect the base zone validation, verification, apply and rollback engine to
  START/RESULT audit v1 envelopes while retaining legacy manifests and history
- connect BIND ACL/secondary, DNSSEC enable/disable/DS confirmation, RPZ
  install/migration and zone lifecycle transactions to the same fail-closed
  START/RESULT audit envelopes without changing their domain behavior
- add read-only `audit list`, `audit show` and `audit export` CLI commands with
  bounded zone, outcome, operation and timezone-aware interval filters plus
  safe text and JSON output independent of BIND configuration availability
- add an F6 read-only TUI audit browser with resource, operation and outcome
  filters, START/RESULT switching, bounded refresh and responsive compact mode
- show a complete record-change summary before the final commit confirmation,
  including counts, validation, backup and BIND activation expectations
- add an explicitly enabled, local-only Git history for managed zone files,
  with dry-run, typed confirmation, RPZ exclusion, remote rejection and fixed
  private permissions; transaction and full-host backups remain mandatory

### Tests

- verify audit allowlisting, sensitive-value rejection, file modes, fsync-safe
  append behavior, corrupt-line isolation and guarded retention
- verify canonical base-transaction outcomes, fail-closed audit startup,
  rollback reporting, relative references and exclusion of raw metadata
- verify family-adapter outcome mapping, bounded validation summaries,
  relative manifest/backup references, rollback results and rejection of
  sensitive reasons before START is persisted
- verify audit CLI filtering, transaction detail pairs, text/JSON export,
  configuration independence and sanitized corrupt-record diagnostics
- verify TUI audit filtering, allowlisted details, compact terminal rendering,
  synthetic fixtures and mandatory pre-commit record summaries
- verify local Git history opt-in, dry-run, confirmation, atomic snapshots,
  remote rejection and default exclusion of automatically managed RPZ zones

### Documentation

- audit the existing transaction manifests, backups, identifiers and history,
  and define the privacy-safe, versioned `zonectl.audit/v1` data contract for
  ZoneCTL 4.12 without changing production behavior

## 4.11.0 - 2026-09-01

### Changed

- extend the isolated screenshot demonstrator with synthetic ACL/secondary,
  successful transaction and completed rollback views using production TUI
  message and transaction renderers, and publish their metadata-free captures
- document Polish and English disaster-recovery procedures for a failed zone
  transaction, unavailable BIND service and complete host restoration,
  including DNSSEC and managed RPZ verification gates
- normalize Python sources and tests with Ruff, and enforce formatting plus
  lint checks in the quality-gate workflow

### Tests

- validate that the Polish and English record-example catalogs cover every
  type exposed by ZoneCTL and that every documented RDATA value remains
  accepted by the production form validator
- exercise framed wait dialogs and message views against strict bounds for
  compact, VT100-sized, xterm-sized and wide terminals; verify UTF-8 and ASCII
  animation frames plus Home/End sequences used by common terminal profiles
- validate accepted `inline-signing yes`, rejected policy combinations using
  `inline-signing no`, and invalid values with real BIND tools in an isolated
  configuration, including discovery, lifecycle protection and
  duplicate-enablement guards

## 4.10.1 - 2026-08-31

### Added

- an isolated, deterministic TUI demonstrator renders documentation views
  without reading host, network or production BIND state
- six synthetic screenshots document the main wait dialog, BIND summary,
  DNSSEC status, record list and guarded record and zone forms
- screenshot privacy tests reject host or network access, non-reserved demo
  data and textual PNG metadata

### Documentation

- synchronize the Polish project overview, screenshot gallery and roadmap
  with the completed 4.10 release and the remaining 4.11 quality scope

## 4.10.0 - 2026-08-27

### Added

- a side-effect-free TUI wait-indicator model provides deterministic Braille
  and ASCII animation frames, elapsed-time presentation, non-interactive
  suppression and explicit semantic completion results as the foundation for
  ZoneCTL 4.10 integrations
- the main TUI zone refresh now renders the shared centered wait dialog while
  its existing background worker scans zones, temporarily suppresses actions
  that could leave the modal operation, then returns directly to the updated
  zone list and its checked counter without a redundant completion banner
- the read-only secondary propagation audit uses a shared non-cancellable
  centered and framed wait view, keeping curses responsive while preserving
  the health gate's existing commands, retry timing and result semantics
- committing changes from both record-editing views now uses the same centered,
  non-cancellable wait dialog while preserving the existing transaction
  result, validation, activation and rollback flow
- ACL, secondary-group and zone-secondary assignment commits use the shared
  wait dialog across validation, BIND activation and operational checks
- zone creation, BIND/DNSSEC onboarding import, managed-zone migration and
  managed-file relocation now use the same wait dialog for their commit and
  activation phases
- DNSSEC enablement, DS confirmation, withdrawal backup and finalization use
  non-cancellable wait dialogs while their transactional validation and BIND
  activation complete
- an AST-based regression audit rejects any new TUI `commit=True` call that
  bypasses the shared wait dialog, while explicitly checking the two internal
  DNSSEC commit helpers at their framed call sites
- transactional dry-runs for onboarding, ACL, secondary assignment and
  managed-zone migration or relocation display the same responsive wait
  dialog while isolated BIND validation runs
- DNSSEC status refreshes, delegation checks and all DNSSEC/DS dry-runs use
  framed wait views during KASP, resolver and authoritative-server queries
- RPZ environment reports, BIND onboarding discovery and refresh, bulk DNSSEC
  readiness audits and the DNSSEC import pre-gate complete the coverage of
  TUI operations that invoke external services or potentially slow checks
- F3 on an RPZ row opens the framed integration report, while Enter preserves
  the domain-details path and its read-only F3 record preview
- the RPZ report remains open after loading; F3 or `r` reruns the framed
  environment check, while q, Esc, Backspace and F10 return to the zone list
- Home and End on the main list select the first and last actual domains,
  skipping group-header rows
- refreshing zone details and the post-migration status check use the framed
  wait view instead of an inline terminal notice
- opening a record list creates and parses a new edit session behind the wait
  dialog, which is especially visible for large RPZ files

### Fixed

- the main TUI restores timed input polling after modal wait views, allowing
  an asynchronous zone refresh to remove its dialog immediately on completion
  without requiring an extra keypress

### Verification

- CI-built wheel and Debian artifacts for 4.10.0 passed SHA-256, metadata,
  entry-point and package-content checks, including confirmation that the DEB
  does not ship `/etc/bind`
- a production upgrade from 4.9.0-1 to 4.10.0-1 preserved BIND configuration
  structure, metadata and all non-RPZ content; the sole concurrent RPZ content
  change was attributed by systemd timestamps and logs to the scheduled,
  successful `zonectl-cert-rpz.service` run
- post-upgrade validation passed `named-checkconf`, `named-checkzone`, active
  BIND state and a visual audit of refresh, RPZ loading and Home/End navigation

## 4.9.0 - 2026-08-25

### Fixed

- zone creation validates the root BIND configuration instead of the managed
  zone index alone, preserving access to ACL and `remote-servers` definitions
  supplied by other included configuration files

### Safety

- a pinned, strict mypy job incrementally type-checks the new quarantine
  retention, guarded purge and public-API audit modules without imposing the
  existing type debt of the entire codebase on unrelated changes; zone create,
  disable and restore transactions are included after annotating their shared
  lifecycle date provider; quarantine packaging and recovery now share the
  same strict gate, including typed manifest integrity and metadata checks;
  BIND discovery and managed-zone migration and relocation are covered as
  well, followed by audit-manifest privacy, ACL impact, secondary health and
  BIND configuration parsing; secondary planning and ACL/secondary
  transactions, inactive-zone inventory and inter-process edit locks are
  included in the same incremental gate, followed by lossless document
  adaptation, zone serialization, candidate writing, audit logging, the core
  transaction engine and zone edit sessions; managed RPZ installation and
  external RPZ migration are now covered too, followed by record editing,
  zone creation forms and shared TUI dialogs; DNSSEC enablement and multi-zone
  editing complete strict typing coverage of the core module set; all TUI
  helper modules are now covered as well, isolating the remaining interface
  type debt in the main curses application; the first curses typing pass
  annotates shared sorting and rendering helpers and reduces its mypy report
  from 100 errors to 56, while the second pass covers BIND onboarding, DNSSEC
  onboarding and project information views and reduces the remainder to 33;
  typed transaction result views, record validation, multi-zone sessions and
  DNSSEC operation plans reduce the remaining report to 15; typing the BIND
  access editors and managed-zone migration flows completes strict mypy
  coverage of the main curses application and adds it to CI; the first CLI
  pass isolates BIND access, ACL, secondary, onboarding and managed RPZ
  command results, reducing errors owned by `cli.py` from 304 to 196 without
  yet admitting the incomplete module to the strict gate; a second pass
  separates managed RPZ installation, external RPZ migration and BIND access
  inventory or audit values, reducing the remaining CLI report to 139; typed
  DS confirmation, serial finalization, DNSSEC withdrawal planning, apply and
  recovery backup results reduce it further to 95; separating DNSSEC enable,
  DS health checks and withdrawal confirmation values leaves 75 CLI errors;
  typed DNSSEC reporting, managed-zone migration, lifecycle safety inventory
  and quarantine retention reporting reduce the remainder to 51; separating
  purge, quarantine recovery, disable, restore and create transaction values
  leaves only 12 CLI errors before final admission to the strict gate; the
  final pass types shared CLI helpers, removes the remaining cross-branch
  inference collisions and adds `cli.py` to CI, while explicitly isolating
  the unchanged `legacy_v220.py` compatibility implementation

- a dependency-free AST audit inventories missing public API docstrings, while
  CI initially enforces complete documentation only for the new critical
  quarantine retention and purge modules plus zone create, disable and restore
  transactions, quarantine recovery and managed migration or relocation

- a read-only quarantine retention plan classifies verified packages as
  retained or eligible after a configurable period and blocks damaged,
  incomplete or inconsistent manifests without deleting data
- permanent quarantine purge is a separate dry-run-first operation requiring
  an eligible verified package, reason, exact zone and package confirmations;
  it rechecks all gates immediately before deletion and retains an external
  audit manifest; atomic staging and a verified recovery archive preserve a
  recoverable artifact when deletion fails

- a read-only GitHub Actions quality gate runs the complete suite on Python
  3.11 and 3.13 with isolated BIND validators and rejects whitespace errors
  or accidental executable bits on documentation and Python sources
- an isolated Debian 13 build job creates wheel and DEB artifacts, runs package
  tests and Lintian, verifies metadata and the absence of `/etc/bind`, and
  uploads SHA-256-protected outputs without publishing a release
- GitHub workflows use the Node.js 24 generations of checkout, Python setup
  and artifact upload actions
- release publication is manual and requires an existing version-matched tag,
  explicit operator confirmation and successful package artifacts built from
  the exact tagged commit before a write-scoped job can create GitHub Release
- regression coverage verifies `named-checkconf` with definitions available
  only through the root configuration context
- forced-failure matrices now cover creation, disable/restore,
  quarantine/recovery and managed migration/relocation, including file
  metadata, package integrity and explicit `ROLLBACK-FAILED` outcomes

### Verified

- CI-built wheel and Debian artifacts for 4.9.0 passed SHA-256 verification,
  Debian metadata and content checks, including the absence of `/etc/bind`
- a production upgrade from 4.8.3-1 to 4.9.0-1 preserved the complete
  structure, ownership, modes and file contents of `/etc/bind`; BIND remained
  active and the read-only environment report confirmed 23 loaded primary
  zones, 19 DNSSEC zones and a healthy managed RPZ integration
- a controlled drill on a synthetic, non-delegated zone completed creation,
  disable, restore, quarantine and package recovery against a live BIND
  instance
- an initial validation failure restored the complete pre-transaction state;
  after the root-context fix, the full lifecycle completed and the synthetic
  zone was removed from active configuration while verified recovery packages
  were retained for audit
- a permanent-purge drill removed only a synthetic, non-BIND quarantine
  package after retention and dry-run gates; atomic staging, recovery archive
  verification and the external `PURGED` manifest completed successfully,
  while all existing packages and active BIND remained unchanged

## 4.8.3 - 2026-08-21

### Added

- read-only ACL and secondary impact reports with affected roles, zones,
  candidate differences, dependency blockers and explicit risk levels
- operational secondary audits verifying authoritative SOA answers and serial
  agreement while keeping RPZ zones in their separate profile
- isolated rollback drills using the real `named-checkconf` validator without
  contacting production `rndc`
- guarded relocation of zone files whose declarations are already managed in
  `zonectl-zones.d` but still reference a legacy storage directory

### Changed

- ACL, secondary-group and zone-assignment commits require an operator reason
- the TUI presents impact, risk and AA/SOA health before guarded changes
- the shared TUI text editor now handles the initial value, cursor movement,
  Home, End, Delete and xterm/PuTTY escape sequences consistently

### Safety

- high-risk removal of the final administration, query, recursion, transfer or
  notify endpoint is blocked before backup and configuration writes
- post-activation gates verify the active configuration and secondary SOA/AA
  state, with automatic rollback on failure
- audit manifests use an explicit field allowlist, redact secret material and
  record SHA-256, entries, UID, GID and file mode before and after operations
- forced-failure tests cover validation, activation, semantic and operational
  gates, successful rollback and `ROLLBACK-FAILED`
- managed file relocation validates the zone candidate and BIND configuration,
  confirms the active path through `rndc zonestatus` and retires the old file
  only after all post-activation gates pass

### Verified

- production validation used impact analysis, a no-change plan, dry-run,
  secondary health audit and configuration checksums without modifying BIND
- the DNSSEC test zone reached a fully active chain of trust with all KASP
  states and DS at `omnipresent`
- more than 700 automated tests pass before release packaging

## 4.8.2 - 2026-08-18

### Changed

- the read-only RPZ panel now distinguishes `ACTIVE`, `DELAYED`, `STALE`,
  `FAILED` and `DISABLED`, shows the previous and next timer runs, and gives a
  contextual operator recommendation
- a new read-only `bind rpz-managed-plan` command describes the future managed
  installation and blocks silent takeover of an existing external updater
- `bind rpz-external-migration-plan` inventories external artifacts by metadata
  and SHA-256 and designs a reversible cutover without stopping the live timer
- an isolated RPZ migration dry-run validates copied updater and unit candidates,
  the active zone and BIND configuration without writing system paths or switching timers
- the guarded RPZ migration transaction requires commit, activation and exact
  zone confirmation, verifies source hashes and restores the external timer on failure
- the post-activation gate verifies managed timer state, service result, RPZ
  serial and freshness, external timer shutdown and continued BIND availability
- environment discovery and the TUI automatically prefer installed ZoneCTL
  RPZ units and report `MANAGED` after a successful migration
- fresh installation rebases only the published `$ORIGIN hole.cert.pl.` onto
  the private RPZ zone, preserving relative triggers and the public sinkhole
- inaccessible root-owned MANAGED paths are reported as conflicts instead of
  raising `PermissionError` in read-only planning

### Verified

- a live external CERT Polska RPZ updater was migrated to `MANAGED`; the new
  timer remained enabled and active, the service returned `success`, the RPZ
  serial advanced, BIND stayed active and the previous timer was disabled
- DNSSEC workflows can advance through readiness refresh, DS publication
  checks and guarded KASP confirmation directly from the contextual TUI action
- the DNSSEC screen rediscovers the active BIND declaration after every
  operation, preventing a successfully enabled zone from remaining displayed
  as `UNSIGNED`
- fresh installation was verified on Debian 13: guarded commit, BIND load,
  277k+ nodes, active timer, successful updater, freshness gate and a real RPZ
  rewrite to the CERT Polska sinkhole

## 4.8.1 - 2026-08-13

### Changed

- replaced production DNS names in public examples, documentation, defaults
  and tests with reserved example domains
- added a mandatory release privacy checklist and an automated GitHub Actions
  public-data guard

### Safety

- a regression test rejects known production DNS namespaces in public project
  materials
- the release process now requires a staged-diff privacy review before tags
  and packages are published

### Verified

- the public-name audit returned no findings
- 614 automated tests passed before release preparation

## 4.8.0 - 2026-08-13

### Added

- read-only discovery of existing BIND configuration, managed declarations,
  legacy zones, DNSSEC zones and external RPZ integrations
- guarded first-run onboarding with plans, dry-runs, backups, validation,
  activation checks and rollback
- dedicated DNSSEC onboarding gates preserving policy, keys, KASP and the
  public chain of trust
- bulk read-only DNSSEC readiness audit and detailed blocker categories
- live CERT Polska RPZ freshness, timer, service, serial and node reporting

### Changed

- the complete TUI now follows the ZoneCTL 4.8 two-panel visual contract,
  including zones, records, environment, DNSSEC and transaction results
- context-sensitive footers expose only actions that are currently available
- onboarding lists refresh after every completed import

### Safety

- discovery and readiness reports never modify BIND
- legacy and DNSSEC imports remain separate, explicitly confirmed workflows
- existing external RPZ automation is detected and monitored without being
  overwritten or silently adopted
- managed CERT Polska RPZ installation is deliberately deferred until its
  root/systemd transaction and rollback have independent production tests

### Verified

- all legacy primary declarations were imported to per-zone managed files
  without changing their zone data or served SOA serials
- an active DNSSEC zone was imported with unchanged DNSKEY, DS, KASP policy
  and authoritative responses
- the production CERT Polska RPZ timer remained active and externally managed
- 613 automated tests passed before release preparation

## 4.7.0 - 2026-08-12

### Added

- inventory, planning and transactional migration of legacy zone declarations
  to one managed file per zone
- BIND ACL and secondary-group inventory, audit and impact reporting
- validated full-list ACL and secondary-group editing in CLI and TUI
- transactional assignment of primary zones to complete notify/transfer pairs
- Debian package metadata and the single supported `zctl` entry point

### Changed

- TUI exposes BIND access administration under `F9` and zone secondary
  assignment under `F5`
- ACL and secondary editors use the Midnight Commander key model
- managed declarations are indexed by `/etc/bind/zonectl-zones.conf`

### Safety

- all configuration writes use a plan, isolated `named-checkconf`, backup,
  atomic replacement, controlled `rndc reconfig`, manifest and rollback
- RPZ, DNSSEC and secondary declarations remain blocked from ordinary legacy
  migration
- `trusted` cannot be empty or lose `localhost`; invalid and duplicate ACL
  entries are rejected
- zone assignment always changes complete notify/transfer pairs

### Verified

- `nursery.example.pl` was migrated transactionally without changing its zone file,
  SOA serial or availability
- production `trusted` was corrected transactionally and passed the BIND audit
- production secondary groups and zone assignments passed read-only validation
- 556 automated tests passed before release preparation

## 4.6.0 - 2026-08-11

### Added

- read-only DNSSEC report covering BIND configuration, KASP, keys, DNSKEY,
  RRSIG, calculated DS and public DS visibility
- transactional DNSSEC enablement with planning, dry-run, backups, validation,
  activation checks and rollback
- multi-resolver DS verification and controlled KASP confirmation of published
  or withdrawn DS state
- verified recovery packages and a staged `insecure`/`finalize` DNSSEC
  withdrawal workflow
- DNSSEC status and guarded lifecycle actions in the TUI
- safe SOA serial preparation before serving an unsigned zone to secondaries

### Changed

- TUI shortcuts follow the Midnight Commander model: `Insert`, `F3`, `F4`,
  `F8`/`Delete`, `F2` and `F10`
- DNSSEC reports provide workflow stage, progress, earliest next check and a
  precise operator action
- long TUI messages wrap and scroll instead of being truncated

### Safety

- RPZ zones are blocked independently in CLI and TUI DNSSEC write workflows
- DNSSEC withdrawal cannot proceed until DS disappearance and required KASP
  states are confirmed by fresh checks
- finalization is blocked unless the source SOA serial is strictly newer than
  the serial currently served from the inline-signed zone
- key material and verified recovery packages are retained after finalization

### Verified

- DNSSEC enablement was completed and externally validated for `services.example.pl`
- DNSSEC withdrawal was completed for `legacy.example.pl`; all seven
  authoritative servers served unsigned serial `2026081101`, no authoritative
  DNSKEY remained, and DS was absent through three public resolvers
- 475 automated tests passed before release preparation

## 4.5.0 - 2026-07-31

### Added

- full-screen TUI wizard for creating and activating primary DNS zones
- shared high-contrast active-field styling for zone and record forms
- visible `▶` marker and current-field label with a monochrome fallback

### Changed

- the main TUI exposes zone creation under the `n` shortcut
- zone creation reuses the validated 4.4 lifecycle planner and transaction
- zone, add-record and edit-record forms now share consistent navigation cues

### Safety

- the wizard validates all values and displays the generated zone plan before
  asking for an explicit COMMIT confirmation
- cancellation leaves BIND configuration and zone files unchanged
- 330 automated tests pass before release preparation

## 4.4.0 - 2026-07-31

### Added

- side-effect-free plans and transactional CLI creation of primary zones
- one managed BIND declaration file per ZoneCTL-created zone
- transactional bootstrap of the managed BIND include structure
- reversible zone disable and restore operations with manifests and rollback
- protected quarantine packages containing zone data, declarations, metadata
  and SHA-256 checksums
- non-destructive restore from an explicitly selected quarantine package
- read-only inventory of disabled zones and every retained quarantine package
- zone safety report for RPZ, DNSSEC policy and inline-signing profiles

### Changed

- zone files inherit owner and group from the parent BIND zone directory
- lifecycle operations use explicit dry-run by default and require `--commit`
- production recovery guidance documents the role of Veeam VM backups
- the development branch now reflects the 4.4 zone-lifecycle scope

### Safety

- creation validates with `named-checkzone` and `named-checkconf` before BIND
  activation, then confirms the loaded zone with `rndc zonestatus`
- failures restore files and configuration to the pre-transaction state
- quarantine requires prior disablement, `--commit` and the full zone name
- automatic RPZ zones cannot enter ordinary lifecycle operations
- DNSSEC-policy and inline-signing zones are reported and conservatively
  blocked from ordinary lifecycle operations
- integration tests use real BIND validators in isolated temporary
  configurations without contacting the production `rndc`

### Verified

- the complete create, activate, disable, restore, quarantine and
  quarantine-restore sequence was exercised against BIND on `tanatos`
- recovery packages remain intact after restoration
- 325 automated tests pass before release preparation

## 4.3.0 - 2026-07-31

### Added

- advanced record filters with field matching, negation, regular expressions
  and TTL comparisons
- strict type-aware validation for IPv4, IPv6 and supported DNS record data
- zone-level consistency checks for SOA, NS, CNAME conflicts, loops,
  duplicates and missing local targets
- session-scoped bulk `SELECT`, `SET` and `DELETE` operations
- unified bulk-operation preview, confirmation and single-step undo
- transaction metadata describing bulk filters, actions and record counts
- multi-zone TUI sessions with persistent per-zone editing buffers
- validate-all workflow before committing changed zones in a multi-zone session

### Changed

- bulk changes are recorded as one transaction and presented by `zctl tx show`
- the main TUI supports selecting zones with Space and opening a multi-zone
  session with `m`
- record edits preserve relative owner notation and inline comments
- validation errors block changes while warnings require explicit confirmation

### Safety

- invalid record values and inconsistent zone structures are rejected before
  candidate installation
- all changed zones are validated before the first multi-zone COMMIT
- each zone retains its own lock, backup, manifest and rollback boundary
- multi-zone processing stops after the first failed transaction
- multi-zone sessions never claim cross-zone atomicity

## 4.2.0 - 2026-07-30

### Added

- unified diff preview before committing zone changes
- protected export of pending changes without modifying the active zone
- persistent transaction manifest history with CLI history and detail views
- undo of the latest change in the current editing session
- global read-only mode for diagnostics and restricted operator access
- exclusive per-zone editing locks with operator, host, PID and start-time metadata
- automatic recovery from stale editing-lock files after process failure

### Changed

- transaction results now use one presentation layer in CLI and TUI
- edited records preserve relative owner notation and inline comments
- the TUI clearly marks read-only sessions and hides write actions
- read-only sessions can inspect a zone without blocking other readers
- operational documentation now includes manual BIND rollback and editing-lock procedures

### Fixed

- failed `named-checkzone` validation cannot modify the active zone
- failed `rndc reload` restores the original zone file
- transaction audit completion no longer duplicates rollback metadata
- modal TUI messages wait for an explicit key press

### Safety

- concurrent writable sessions for the same zone are rejected
- `apply --commit` and `rollback --commit` are blocked in read-only mode
- transaction failure, rollback and Pending Changes commit paths have dedicated tests

## 4.1.2 - 2026-07-30

### Fixed

- function keys no longer close the main TUI unexpectedly
- F1-F5 sequences used by PuTTY's Linux terminal mode are recognized
- F10 now exits the main TUI intentionally; `q` and `Esc` remain available

## 4.1.1 - 2026-07-30

### Added

- configurable health profiles for zones
- RPZ health checks based on syntax, BIND load status and file age
- RPZ-specific status presentation in the TUI

### Changed

- `cert-rpz.local` no longer requires public SOA or DNSSEC checks
- package implementation moved to the `zonectl` namespace
- system paths migrated to the ZoneCTL directory layout

### Compatibility

- the `elkman-dns` command remains available with a deprecation warning
- the `elkman_dns` Python namespace remains as a compatibility shim

## 3.2.0 - 2026-07-29

### Added

- source-preserving BIND zone editor
- automatic discovery of primary zones from the active BIND configuration
- `ZoneDocument`, `ZoneDocumentAdapter` and `ZoneEditSession`
- transactional saving directly from the TUI
- automatic SOA serial increment
- save confirmation and detailed transaction result view
- project credits in the main TUI view
- release-based deployment under `/opt/elkman-dns/releases`

### Changed

- BIND configuration is now the primary source of truth for zone names and files
- `zones.conf` is now an optional override and compatibility layer
- CLI and TUI display the package version dynamically
- TUI receives `ToolkitConfig` and uses `TransactionEngine`
- package version updated to `3.2.0`

### Removed

- legacy root-level `install.sh`
- legacy root-level `uninstall.sh`
- hard-coded application versions in CLI and TUI
- model-specific identifier from project credits

## 3.1.0 - 2026-07-28

### Added

- transaction layer
- zone validation
- atomic zone installation
- automatic backup
- rollback support
- audit log
- transaction history
- dry-run mode
- BIND reload verification
