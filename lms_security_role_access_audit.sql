/*
Purpose
-------
Report SumTotal Learn security-role access for the active internal population.

This answers the access-review request as a role-assignment audit, not as a
study-specific access report. SumTotal roles are assigned by domain; inherited
domain copies of the listed Global roles are mapped back to their Global base
role so they are not missed.

Result sets
-----------
1. Role summary: the supplied role catalog and current internal holder counts.
2. Current ACL: one row per active internal person/security-role/domain.
3. Access changes: actual role grants, reinstatements, and revocations.

Important interpretation
------------------------
- "Granted" is an active assignment inserted into PERSONDOMAIN.
- "Reinstated" is a previously deleted assignment returned to active status.
- "Revoked" is an active assignment changed to deleted status.
- A change from one role to another normally appears as a revocation of the old
  role plus a grant/reinstatement of the new role; there is no separate atomic
  "role changed" event.
- Unchanged UPD audit rows are intentionally excluded. Batch synchronization
  frequently updates ModifiedDate without changing access.
- Audit timestamps are returned exactly as stored by the SumTotal database.
  Confirm the database/application timezone before external delivery.
- LOGACTIONBY identifies the executing application/database identity. It may be
  a service account and does not always identify the initiating human.
*/

SET NOCOUNT ON;

DECLARE @AuditStartDate datetime2 = DATEADD(year, -1, SYSDATETIME());
DECLARE @AuditEndDate   datetime2 = NULL; -- exclusive; NULL means through now
DECLARE @IncludeDefaultLearner bit = 1;
DECLARE @CurrentInternalPopulationOnly bit = 1;

DROP TABLE IF EXISTS #WantedRoles;
DROP TABLE IF EXISTS #ScopedRoles;
DROP TABLE IF EXISTS #RoleAccessEvents;

CREATE TABLE #WantedRoles
(
    RoleName nvarchar(255) NOT NULL PRIMARY KEY
);

INSERT INTO #WantedRoles (RoleName)
VALUES
    (N'Audience Administrator'),
    (N'EL - Program Delivery'),
    (N'Learning Activity Administrator'),
    (N'Learning Business Administrator'),
    (N'PPD - Auditor'),
    (N'PPD - Content Publishing'),
    (N'PPD - Curriculum Management'),
    (N'PPD - DomainAdmins'),
    (N'PPD - Instructor'),
    (N'PPD - Learner'),
    (N'PPD - Manager'),
    (N'PPD - Project Manager'),
    (N'PPD - Report Publisher'),
    (N'PPD - Training Coordinator'),
    (N'PPD - Training Coordinator II'),
    (N'Program Delivery'),
    (N'Reporting Administrator'),
    (N'System - Administrator'),
    (N'System - Domain Administrator'),
    (N'System - Guest'),
    (N'System - Guest Account'),
    (N'System - Instructor'),
    (N'System - Learner'),
    (N'System - Manager'),
    (N'System - Recruiting Agency User'),
    (N'System - Training Coordinator');

/* Map each Global role to itself and every domain-specific copy that derives
   from it. Role_BaseRoleFK is the reliable link; the displayed suffix
   "( Global )" is not used as a join key. */
SELECT
    applied.Role_PK AS AppliedRolePK,
    base_role.Role_PK AS BaseRolePK,
    base_role.Role_Name AS SecurityRole,
    base_role.Role_DefaultInd AS IsDefaultRole,
    base_role.Role_ActiveInd AS BaseRoleIsActive,
    applied.Role_ActiveInd AS AppliedRoleIsActive,
    applied.Role_DomainFK AS AppliedDomainFK,
    CAST(CASE WHEN applied.Role_PK = base_role.Role_PK THEN 0 ELSE 1 END AS bit)
        AS IsDomainCopy
INTO #ScopedRoles
FROM #WantedRoles AS wanted
JOIN dbo.IWC_ROLE AS base_role
  ON base_role.Role_Name = wanted.RoleName
 AND base_role.Role_DomainFK = -1
JOIN dbo.IWC_ROLE AS applied
  ON applied.Role_BaseRoleFK = base_role.Role_PK;

CREATE UNIQUE CLUSTERED INDEX IX_ScopedRoles_AppliedRolePK
    ON #ScopedRoles (AppliedRolePK);

/* Build true access-state transitions from CFR_PERSONDOMAIN. Exact duplicate
   audit rows are collapsed before sequencing. The sequence is evaluated over
   all retained history so the first event in the requested display window is
   classified against its real predecessor. */
;WITH DeduplicatedAudit AS
(
    SELECT
        audit_row.Tbl_Pk,
        audit_row.PersonFK,
        audit_row.DomainFK,
        audit_row.RoleFK,
        scoped.BaseRolePK,
        scoped.SecurityRole,
        scoped.IsDefaultRole,
        audit_row.LOGACTION,
        audit_row.LOGACTIONBY,
        audit_row.LOGACTIONTM,
        audit_row.TxnID,
        audit_row.Deleted,
        audit_row.CreatedDate,
        audit_row.ModifiedDate,
        audit_row.CreatedBy,
        audit_row.ModifiedBy,
        ROW_NUMBER() OVER
        (
            PARTITION BY
                audit_row.PersonFK,
                audit_row.DomainFK,
                audit_row.RoleFK,
                audit_row.LOGACTION,
                audit_row.LOGACTIONTM,
                audit_row.TxnID,
                audit_row.Deleted
            ORDER BY audit_row.Tbl_Pk
        ) AS DuplicateNumber
    FROM dbo.CFR_PERSONDOMAIN AS audit_row
    JOIN #ScopedRoles AS scoped
      ON scoped.AppliedRolePK = audit_row.RoleFK
),
SequencedAudit AS
(
    SELECT
        dedup.*,
        LAG(dedup.Deleted) OVER
        (
            PARTITION BY dedup.PersonFK, dedup.DomainFK, dedup.RoleFK
            ORDER BY dedup.LOGACTIONTM, dedup.Tbl_Pk
        ) AS PreviousDeleted
    FROM DeduplicatedAudit AS dedup
    WHERE dedup.DuplicateNumber = 1
),
ClassifiedEvents AS
(
    SELECT
        sequenced.*,
        CASE
            WHEN sequenced.LOGACTION = N'INS' AND sequenced.Deleted = 0
                THEN N'Granted'
            WHEN sequenced.PreviousDeleted = 1 AND sequenced.Deleted = 0
                THEN N'Reinstated'
            WHEN sequenced.PreviousDeleted = 0 AND sequenced.Deleted <> 0
                THEN N'Revoked'
            WHEN sequenced.PreviousDeleted IS NULL
             AND sequenced.LOGACTION = N'DEL'
             AND sequenced.Deleted <> 0
                THEN N'Revoked'
        END AS AccessEvent
    FROM SequencedAudit AS sequenced
)
SELECT
    classified.Tbl_Pk AS AuditRowPK,
    classified.PersonFK,
    classified.DomainFK,
    classified.RoleFK,
    classified.BaseRolePK,
    classified.SecurityRole,
    classified.IsDefaultRole,
    classified.AccessEvent,
    classified.LOGACTION AS RawAuditAction,
    classified.LOGACTIONTM AS AccessEventDate,
    classified.LOGACTIONBY AS ActionBy,
    classified.TxnID,
    classified.CreatedDate AS OriginalAssignmentCreatedDate,
    classified.CreatedBy AS OriginalAssignmentCreatedBy,
    classified.ModifiedDate AS AssignmentRecordModifiedDate,
    classified.ModifiedBy AS AssignmentRecordModifiedBy
INTO #RoleAccessEvents
FROM ClassifiedEvents AS classified
WHERE classified.AccessEvent IS NOT NULL;

CREATE CLUSTERED INDEX IX_RoleAccessEvents_AssignmentDate
    ON #RoleAccessEvents (PersonFK, DomainFK, RoleFK, AccessEventDate);

/* -------------------------------------------------------------------------
   Result set 1: supplied role catalog and current active-internal holder count
   ------------------------------------------------------------------------- */
;WITH CurrentInternalAssignments AS
(
    SELECT DISTINCT
        person_domain.PersonFK,
        scoped.BaseRolePK,
        scoped.SecurityRole
    FROM dbo.PERSONDOMAIN AS person_domain
    JOIN #ScopedRoles AS scoped
      ON scoped.AppliedRolePK = person_domain.RoleFK
    JOIN dbo.PERSON AS person_row
      ON person_row.PersonPK = person_domain.PersonFK
    WHERE person_domain.Deleted = 0
      AND person_row.Active = 1
      AND person_row.Deleted = 0
      AND person_row.InternalInd = 1
)
SELECT
    wanted.RoleName AS SecurityRole,
    CASE WHEN base_role.Role_DefaultInd = 1 THEN N'Yes' ELSE N'No' END AS DefaultRole,
    N'Global' AS DefinedDomain,
    CASE WHEN base_role.Role_ActiveInd = 1 THEN N'Active' ELSE N'Inactive' END AS RoleStatus,
    COUNT(DISTINCT current_assignment.PersonFK) AS CurrentActiveInternalHolders,
    COUNT(DISTINCT applied.AppliedRolePK) AS RoleInstancesIncludingDomainCopies
FROM #WantedRoles AS wanted
LEFT JOIN dbo.IWC_ROLE AS base_role
  ON base_role.Role_Name = wanted.RoleName
 AND base_role.Role_DomainFK = -1
LEFT JOIN #ScopedRoles AS applied
  ON applied.BaseRolePK = base_role.Role_PK
LEFT JOIN CurrentInternalAssignments AS current_assignment
  ON current_assignment.BaseRolePK = base_role.Role_PK
GROUP BY
    wanted.RoleName,
    base_role.Role_DefaultInd,
    base_role.Role_ActiveInd
ORDER BY wanted.RoleName;

/* -------------------------------------------------------------------------
   Result set 2: current access-control list for active internal people
   ------------------------------------------------------------------------- */
;WITH RankedLogin AS
(
    SELECT
        user_login.PersonFK,
        user_login.UserName,
        user_login.UserEnabled,
        user_login.CreatedDate AS AccountCreatedDate,
        user_login.ModifiedDate AS AccountModifiedDate,
        user_login.ModifiedBy AS AccountModifiedBy,
        ROW_NUMBER() OVER
        (
            PARTITION BY user_login.PersonFK
            ORDER BY user_login.UserEnabled DESC,
                     user_login.ModifiedDate DESC,
                     user_login.CreatedDate DESC
        ) AS LoginNumber
    FROM dbo.USERLOGIN AS user_login
),
CurrentScopedAssignments AS
(
    SELECT
        person_domain.PersonFK,
        person_domain.DomainFK,
        person_domain.RoleFK,
        person_domain.CreatedDate AS AssignmentRecordCreatedDate,
        person_domain.CreatedBy AS AssignmentRecordCreatedBy,
        person_domain.ModifiedDate AS AssignmentRecordModifiedDate,
        person_domain.ModifiedBy AS AssignmentRecordModifiedBy,
        scoped.BaseRolePK,
        scoped.SecurityRole,
        scoped.IsDefaultRole,
        scoped.BaseRoleIsActive,
        scoped.AppliedRoleIsActive
    FROM dbo.PERSONDOMAIN AS person_domain
    JOIN #ScopedRoles AS scoped
      ON scoped.AppliedRolePK = person_domain.RoleFK
    WHERE person_domain.Deleted = 0
      AND (@IncludeDefaultLearner = 1 OR scoped.IsDefaultRole = 0)
),
AccessLifecycle AS
(
    SELECT
        event_row.PersonFK,
        event_row.DomainFK,
        event_row.RoleFK,
        MAX(CASE WHEN event_row.AccessEvent IN (N'Granted', N'Reinstated')
                 THEN event_row.AccessEventDate END) AS MostRecentGrantDate,
        MAX(CASE WHEN event_row.AccessEvent = N'Revoked'
                 THEN event_row.AccessEventDate END) AS MostRecentRevokeDate,
        MAX(event_row.AccessEventDate) AS MostRecentAccessChangeDate
    FROM #RoleAccessEvents AS event_row
    GROUP BY event_row.PersonFK, event_row.DomainFK, event_row.RoleFK
)
SELECT
    person_row.PersonNumber AS UserID,
    person_row.FullName,
    person_row.CompanyCd AS CompanyCode,
    person_row.CompanyName,
    login_row.UserName,
    CASE WHEN login_row.UserEnabled = 1 THEN N'Enabled' ELSE N'Disabled' END
        AS LoginStatus,
    login_row.AccountCreatedDate,
    login_row.AccountModifiedDate,
    login_row.AccountModifiedBy,
    organization.Code AS DomainCode,
    organization.Name AS DomainName,
    assignment.SecurityRole,
    CASE WHEN assignment.IsDefaultRole = 1 THEN N'Yes' ELSE N'No' END
        AS DefaultRole,
    CASE
        WHEN assignment.RoleFK IS NULL THEN N'No current assignment in listed role set'
        WHEN assignment.BaseRoleIsActive = 1 AND assignment.AppliedRoleIsActive = 1
            THEN N'Active'
        ELSE N'Role definition inactive'
    END AS CurrentRoleAssignmentStatus,
    COALESCE(lifecycle.MostRecentGrantDate,
             assignment.AssignmentRecordCreatedDate) AS RoleGrantedDate,
    lifecycle.MostRecentRevokeDate AS PriorRoleRevocationDate,
    lifecycle.MostRecentAccessChangeDate,
    assignment.AssignmentRecordCreatedBy AS RoleOriginallyCreatedBy,
    assignment.AssignmentRecordModifiedDate,
    assignment.AssignmentRecordModifiedBy
FROM dbo.PERSON AS person_row
LEFT JOIN RankedLogin AS login_row
  ON login_row.PersonFK = person_row.PersonPK
 AND login_row.LoginNumber = 1
LEFT JOIN CurrentScopedAssignments AS assignment
  ON assignment.PersonFK = person_row.PersonPK
LEFT JOIN AccessLifecycle AS lifecycle
  ON lifecycle.PersonFK = assignment.PersonFK
 AND lifecycle.DomainFK = assignment.DomainFK
 AND lifecycle.RoleFK = assignment.RoleFK
LEFT JOIN dbo.ORGANIZATION AS organization
  ON organization.OrganizationPK = assignment.DomainFK
WHERE person_row.Active = 1
  AND person_row.Deleted = 0
  AND person_row.InternalInd = 1
ORDER BY
    person_row.PersonNumber,
    assignment.SecurityRole,
    organization.Code;

/* -------------------------------------------------------------------------
   Result set 3: detailed security-role grants/reinstatements/revocations
   ------------------------------------------------------------------------- */
;WITH RankedSubjectLogin AS
(
    SELECT
        user_login.PersonFK,
        user_login.UserName,
        ROW_NUMBER() OVER
        (
            PARTITION BY user_login.PersonFK
            ORDER BY user_login.UserEnabled DESC,
                     user_login.ModifiedDate DESC,
                     user_login.CreatedDate DESC
        ) AS LoginNumber
    FROM dbo.USERLOGIN AS user_login
),
ActorLookup AS
(
    SELECT
        user_login.UserName,
        MAX(person_row.FullName) AS ActorFullName
    FROM dbo.USERLOGIN AS user_login
    LEFT JOIN dbo.PERSON AS person_row
      ON person_row.PersonPK = user_login.PersonFK
    GROUP BY user_login.UserName
)
SELECT
    subject.PersonNumber AS UserID,
    subject.FullName,
    subject_login.UserName,
    organization.Code AS DomainCode,
    organization.Name AS DomainName,
    event_row.SecurityRole,
    CASE WHEN event_row.IsDefaultRole = 1 THEN N'Yes' ELSE N'No' END
        AS DefaultRole,
    event_row.AccessEvent,
    event_row.AccessEventDate,
    event_row.ActionBy,
    actor.ActorFullName AS ActionByName,
    event_row.RawAuditAction,
    event_row.TxnID AS AuditTransactionID,
    event_row.OriginalAssignmentCreatedDate,
    event_row.OriginalAssignmentCreatedBy,
    event_row.AssignmentRecordModifiedDate,
    event_row.AssignmentRecordModifiedBy
FROM #RoleAccessEvents AS event_row
LEFT JOIN dbo.PERSON AS subject
  ON subject.PersonPK = event_row.PersonFK
LEFT JOIN RankedSubjectLogin AS subject_login
  ON subject_login.PersonFK = event_row.PersonFK
 AND subject_login.LoginNumber = 1
LEFT JOIN dbo.ORGANIZATION AS organization
  ON organization.OrganizationPK = event_row.DomainFK
LEFT JOIN ActorLookup AS actor
  ON actor.UserName = event_row.ActionBy
WHERE (@AuditStartDate IS NULL OR event_row.AccessEventDate >= @AuditStartDate)
  AND (@AuditEndDate IS NULL OR event_row.AccessEventDate < @AuditEndDate)
  AND (@IncludeDefaultLearner = 1 OR event_row.IsDefaultRole = 0)
  AND
  (
      @CurrentInternalPopulationOnly = 0
      OR
      (
          subject.Active = 1
          AND subject.Deleted = 0
          AND subject.InternalInd = 1
      )
  )
ORDER BY
    event_row.AccessEventDate DESC,
    subject.PersonNumber,
    event_row.SecurityRole;

DROP TABLE IF EXISTS #RoleAccessEvents;
DROP TABLE IF EXISTS #ScopedRoles;
DROP TABLE IF EXISTS #WantedRoles;
