# SC-5-03 current schema stewardship inventory

Reviewed against every ordinary table in the exact v21 catalog; licensed report databases are separate and never included. No table is silently classified by a request parameter. Export uses persisted session/recent authentication and selected-profile authorization in one read transaction. Fixed table/column queries and common row/byte/collection budgets apply to JSON and CSV; raw shared provider responses are never persisted by this feature.

The selected-profile export now includes compatibility rules, private achievements/attempt/status, health, wishlist heads, durable target context/witnesses, own schedule preferences, attributable snapshot membership/recovery values and own notification enabled preference. Account metadata contains only the requester's own username. Existing library/notes/tags/backlog/manual estimates/device/observations/searches/wishlist/targets/tracking/consent/events/read-state remain. Internal principal/authority/authorization/context/digest fields are stripped; protected destination and credential fields are never selected. JSON record cells in the tall CSV preserve types and formula mitigation.

Profile purge revokes consent and removes the complete validated FK graph, including noncascading legacy children, compatible events/reads/outbox and profile queues/activations. A shared price job containing a deleted scope is removed as a whole; unaffected members may resubmit under valid authority. Deleting an account preserves shared profiles. Last enabled administrator cannot be deleted. Authorization revision tombstones retain opaque monotonic identity/profile IDs and scopes as revocation correctness state, without deleted personal content; ID sequences are not reset. Minimal deletion audit contains only a new random ID, time and kind. File-supplied secrets are not unlinked or externally revoked; unneeded encrypted installation values are cleared only when no remaining applicable granted scope needs them.

No forensic-erasure claim: freelist/WAL, filesystem snapshots and historical backups remain operator responsibilities. Historical restore blocks all browser access and outbound work pending reconciliation. Unattributed legacy quarantine blocks purge instead of deleting unrelated data or silently retaining known owned content. Populated Phase4/5 cross-profile export/purge, user/shared-profile, late-response deletion and restore regression cases cover these boundaries.

| Table | Export / deletion disposition |
|---|---|
|`achievement_attempts`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`achievement_definitions`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`achievement_progress`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`achievement_status`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`activation_budgets`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`annotations`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`app_users`|Own username only in export manifest; never password/session/other accounts. User deletion cascades personal account dependents; shared profiles remain.|
|`auth_state`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`auth_throttle`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`auth_tokens`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`authorization_revisions`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`backlog`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`backup_history`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`browser_csrf`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`compatibility_events`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`compatibility_rules`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`completion_estimates`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`credential_state`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`deletion_events`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`delivery_outbox`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`device_experience`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`devices`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`enrichment_health`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`enrichment_jobs`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`game_enrichment`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`game_evidence`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`games`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`hash_slots`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`library`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`library_evidence`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`maintenance_schedules`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`memberships`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`notification_configuration`|Requester-owned enabled preference only; principal/destination digest and identity/revision authority excluded. User deletion removes owned configuration.|
|`notification_destination`|Protected installation destination excluded entirely, including host/topic/path and opaque references. Credential/destination management is separate from profile purge.|
|`notification_events`|Personal event metadata represented by scoped price/compatibility events and requester read rows. Profile/event purge removes dependent reads/outbox.|
|`notification_reads`|Only requester reads of events belonging to the selected authorized profile. User/profile/event deletion cascades.|
|`operation_state`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`passwords`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`personal_tags`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`price_current`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_events`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`price_health`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_job_members`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`price_jobs`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`price_lows`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_mappings`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_observations`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_retrieval_scope`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`price_rules`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`price_schedules`|Only requester plus selected-profile kind/cadence/due exported; authority stamps excluded. User/profile deletion removes schedules.|
|`pricing_history`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_history_current`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_refresh_generations`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_refresh_health`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_retailer_heads`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_retailers`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`pricing_shop_map`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`private_metadata_quarantine`|Only snapshot-attributable records exported/purged. Unattributed legacy values excluded from exports and block ambiguous profile purge for operator review.|
|`profile_assignments`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`profile_consent`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`profile_game_evidence`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`profile_games`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`provider_activations`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`provider_budget`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`provider_contracts`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`provider_credentials`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`public_fields`|Shared provider facts/health: excluded from personal export and preserved by profile purge. Provider retention/redistribution gates remain; actual transport closed.|
|`saved_searches`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`schema_history`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`scope_heads`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`security_events`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`sessions`|Security state: excluded from personal export. Owned account/FK secrets removed on user deletion; authorization revision tombstones retained to fence late/regranted work. Global security detail follows retention.|
|`snapshot_items`|Export via snapshots.profile_id join; purge via snapshot ownership graph.|
|`snapshots`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`steam_profiles`|Selected authorized identity in export manifest. Profile purge removes its private FK graph; unrelated identities remain.|
|`sync_health`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`sync_jobs`|Operational/administrative state: excluded from personal export. Scoped queue/activation/cohort dependents removed or fenced by purge; global operation and minimal content-free audit remain.|
|`sync_schedules`|Only requester plus selected-profile scope/cadence/due exported; authority stamps excluded. User/profile deletion removes schedules.|
|`target_context`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`target_witnesses`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`tracking_lows`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`tracking_periods`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`wishlist`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`wishlist_heads`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`wishlist_local_lows`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
|`wishlist_sources`|Selected-profile personal export, bounded and authority-field stripped. Profile purge follows reviewed FKs; no unrelated profile rows.|
