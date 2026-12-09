-- Views that link EU ETS installations to the parent companies whose SBTi targets we test.

-- 1. Each installation's owner group: the ultimate parent if GLEIF records one, otherwise the
--    account holder's own LEI. Ownership is today's, applied to every year, so each group's
--    history covers the plants it owns now (a like-for-like portfolio).
DROP VIEW IF EXISTS v_installation_owner;
CREATE VIEW v_installation_owner AS
SELECT i.registry, i.installation_id, i.account_holder, i.activity_type, i.lei,
       COALESCE(p.ultimate_parent_lei, i.lei) AS group_lei
FROM installations i
LEFT JOIN parents p ON p.lei = i.lei
WHERE i.lei IS NOT NULL;

-- 2. Near-term absolute targets that cover scope 1, one row per company.
--    (EU ETS measures direct, scope 1 emissions at EU sites, so only targets that include scope 1 are testable.)
DROP VIEW IF EXISTS v_scope1_targets;
CREATE VIEW v_scope1_targets AS
SELECT lei, company_name, location, sector, scope, target_value, base_year, target_year,
       full_target_language, target_wording, date_published
FROM targets
WHERE action = 'Target' AND target = 'Near-term' AND type = 'Absolute' AND sub_type = 'Reduction'
  AND scope IN ('1', '1+2', '1+2+3', '1+3') AND lei IS NOT NULL
  AND base_year IS NOT NULL AND target_year IS NOT NULL;

-- 3. Annual EU ETS emissions for each owner group.
DROP VIEW IF EXISTS v_group_emissions;
CREATE VIEW v_group_emissions AS
SELECT o.group_lei, e.year, SUM(e.emissions_t) AS emissions_t, COUNT(DISTINCT e.registry || e.installation_id) AS installations
FROM emissions e
JOIN v_installation_owner o ON o.registry = e.registry AND o.installation_id = e.installation_id
GROUP BY o.group_lei, e.year;

-- 4. Companies with a testable target AND EU ETS emissions under the same LEI (direct or as ultimate parent).
DROP VIEW IF EXISTS v_matched;
CREATE VIEW v_matched AS
SELECT t.*, g.year, g.emissions_t, g.installations
FROM v_scope1_targets t
JOIN v_group_emissions g ON g.group_lei = t.lei;
