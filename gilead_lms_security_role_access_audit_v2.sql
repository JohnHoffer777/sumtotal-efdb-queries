/*
SumTotal Learn security-role access audit

Interpretation:
- This is a role-assignment report, not a study-specific access report.
- Granted = an active PERSONDOMAIN role assignment was inserted.
- Reinstated = a deleted assignment became active again.
- Revoked = an active assignment became deleted.
- A role change is normally a revoke of the old role plus a grant/reinstatement
  of the new role.
- Unchanged UPD rows are excluded because batch synchronization frequently
  updates assignment metadata without changing access.
- Timestamps are returned exactly as stored. Confirm the SumTotal database
  timezone before sending the output externally.
- LOGACTIONBY is the executing identity and can be a service account.

Outputs:
1. Role summary and current active-internal holder counts.
2. Current active-internal access control list.
3. Role grant/reinstatement/revocation detail for the requested audit window.
*/

SET NOCOUNT ON;

DECLARE @AuditStartDate datetime2 = DATEADD(year, -1, SYSDATETIME());
DECLARE @AuditEndDate datetime2 = NULL; -- exclusive; NULL = through now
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

/* Most domain copies link to the Global role through Role_BaseRoleFK. Some
   migrated copies are self-referencing even though their displayed name is
   still "Role name ( Global )". Both signals are needed for full coverage. */
SELECT
    applied.Role_PK AS AppliedRolePK,
    base_role.Role_PK AS BaseRolePK,
    base_role.Role_Name AS SecurityRole,
    base_role.Role_DefaultInd AS IsDefaultRole,
    base_role.Role_ActiveInd AS BaseRoleIsActive,
    applied.Role_ActiveInd AS AppliedRoleIsActive,
    applied.Role_DomainFK AS AppliedDomainFK
INTO #ScopedRoles
FROM #WantedRoles AS wanted
JOIN dbo.IWC_ROLE AS base_role
  ON base_role.Role_Name = wanted.RoleName
 AND base_role.Role_DomainFK = -1
JOIN dbo.IWC_ROLE AS applied
  ON applied.Role_BaseRoleFK = base_role.Role_PK
  OR applied.Role_Name = base_role.Role_Name + N' ( Global )';

CREATE UNIQUE CLUSTERED INDEX IX_ScopedRoles_AppliedRolePK
    ON #ScopedRoles (AppliedRolePK);

/* Derive true access-state transitions from all retained history. Exact
   duplicate audit rows are collapsed before the sequence is evaluated. */
;WITH DeduplicatedAudit AS
(
    SELECT
        a.Tbl_Pk,
        a.PersonFK,
        a.DomainFK,
        a.RoleFK,
        s.BaseRolePK,
        s.SecurityRole,
        s.IsDefaultRole,
        a.LOGACTION,
        a.LOGACTIONBY,
        a.LOGACTIONTM,
        a.TxnID,
        a.Deleted,
        a.CreatedDate,
        a.ModifiedDate,
        a.CreatedBy,
        a.ModifiedBy,
        ROW_NUMBER() OVER
        (
            PARTITION BY
                a.PersonFK, a.DomainFK, a.RoleFK, a.LOGACTION,
                a.LOGACTIONTM, a.TxnID, a.Deleted
            ORDER BY a.Tbl_Pk
        ) AS DuplicateNumber
    FROM dbo.CFR_PERSONDOMAIN AS a
    JOIN #ScopedRoles AS s
      ON s.AppliedRolePK = a.RoleFK
),
SequencedAudit AS
(
    SELECT
        d.*,
        LAG(d.Deleted) OVER
        (
            PARTITION BY d.PersonFK, d.DomainFK, d.RoleFK
            ORDER BY d.LOGACTIONTM, d.Tbl_Pk
        ) AS PreviousDeleted
    FROM DeduplicatedAudit AS d
    WHERE d.DuplicateNumber = 1
),
ClassifiedEvents AS
(
    SELECT
        s.*,
        CASE
            WHEN s.LOGACTION = N'INS' AND s.Deleted = 0 THEN N'Granted'
            WHEN s.PreviousDeleted = 1 AND s.Deleted = 0 THEN N'Reinstated'
            WHEN s.PreviousDeleted = 0 AND s.Deleted <> 0 THEN N'Revoked'
            WHEN s.PreviousDeleted IS NULL
             AND s.LOGACTION = N'DEL'
             AND s.Deleted <> 0 THEN N'Revoked'
        END AS AccessEvent
    FROM SequencedAudit AS s
)
SELECT
    c.Tbl_Pk AS AuditRowPK,
    c.PersonFK,
    c.DomainFK,
    c.RoleFK,
    c.BaseRolePK,
    c.SecurityRole,
    c.IsDefaultRole,
    c.AccessEvent,
    c.LOGACTION AS RawAuditAction,
    c.LOGACTIONTM AS AccessEventDate,
    c.LOGACTIONBY AS ActionBy,
    c.TxnID,
    c.CreatedDate AS OriginalAssignmentCreatedDate,
    c.CreatedBy AS OriginalAssignmentCreatedBy,
    c.ModifiedDate AS AssignmentRecordModifiedDate,
    c.ModifiedBy AS AssignmentRecordModifiedBy
INTO #RoleAccessEvents
FROM ClassifiedEvents AS c
WHERE c.AccessEvent IS NOT NULL;

CREATE CLUSTERED INDEX IX_RoleAccessEvents_AssignmentDate
    ON #RoleAccessEvents (PersonFK, DomainFK, RoleFK, AccessEventDate);

/* Result 1: role summary. */
;WITH CurrentInternalAssignments AS
(
    SELECT DISTINCT
        pd.PersonFK,
        s.BaseRolePK
    FROM dbo.PERSONDOMAIN AS pd
    JOIN #ScopedRoles AS s
      ON s.AppliedRolePK = pd.RoleFK
    JOIN dbo.PERSON AS p
      ON p.PersonPK = pd.PersonFK
    WHERE pd.Deleted = 0
      AND p.Active = 1
      AND p.Deleted = 0
      AND p.InternalInd = 1
)
SELECT
    w.RoleName AS SecurityRole,
    CASE WHEN b.Role_DefaultInd = 1 THEN N'Yes' ELSE N'No' END AS DefaultRole,
    N'Global' AS DefinedDomain,
    CASE WHEN b.Role_ActiveInd = 1 THEN N'Active' ELSE N'Inactive' END AS RoleStatus,
    COUNT(DISTINCT current_assignment.PersonFK) AS CurrentActiveInternalHolders,
    COUNT(DISTINCT applied.AppliedRolePK) AS RoleInstancesIncludingDomainCopies
FROM #WantedRoles AS w
LEFT JOIN dbo.IWC_ROLE AS b
  ON b.Role_Name = w.RoleName
 AND b.Role_DomainFK = -1
LEFT JOIN #ScopedRoles AS applied
  ON applied.BaseRolePK = b.Role_PK
LEFT JOIN CurrentInternalAssignments AS current_assignment
  ON current_assignment.BaseRolePK = b.Role_PK
GROUP BY w.RoleName, b.Role_DefaultInd, b.Role_ActiveInd
ORDER BY w.RoleName;

/* Result 2: current ACL. One row is returned for every current listed
   role/domain assignment. An active internal user with no listed role is still
   returned once with an explicit no-assignment status. */
;WITH RankedLogin AS
(
    SELECT
        ul.PersonFK,
        ul.UserName,
        ul.UserEnabled,
        ul.CreatedDate AS AccountCreatedDate,
        ul.ModifiedDate AS AccountModifiedDate,
        ul.ModifiedBy AS AccountModifiedBy,
        ROW_NUMBER() OVER
        (
            PARTITION BY ul.PersonFK
            ORDER BY ul.UserEnabled DESC, ul.ModifiedDate DESC, ul.CreatedDate DESC
        ) AS LoginNumber
    FROM dbo.USERLOGIN AS ul
),
CurrentScopedAssignments AS
(
    SELECT
        pd.PersonFK,
        pd.DomainFK,
        pd.RoleFK,
        pd.CreatedDate AS AssignmentRecordCreatedDate,
        pd.CreatedBy AS AssignmentRecordCreatedBy,
        pd.ModifiedDate AS AssignmentRecordModifiedDate,
        pd.ModifiedBy AS AssignmentRecordModifiedBy,
        s.SecurityRole,
        s.IsDefaultRole,
        s.BaseRoleIsActive,
        s.AppliedRoleIsActive
    FROM dbo.PERSONDOMAIN AS pd
    JOIN #ScopedRoles AS s
      ON s.AppliedRolePK = pd.RoleFK
    WHERE pd.Deleted = 0
      AND (@IncludeDefaultLearner = 1 OR s.IsDefaultRole = 0)
),
AccessLifecycle AS
(
    SELECT
        e.PersonFK,
        e.DomainFK,
        e.RoleFK,
        MAX(CASE WHEN e.AccessEvent IN (N'Granted', N'Reinstated')
                 THEN e.AccessEventDate END) AS MostRecentGrantDate,
        MAX(CASE WHEN e.AccessEvent = N'Revoked'
                 THEN e.AccessEventDate END) AS MostRecentRevokeDate,
        MAX(e.AccessEventDate) AS MostRecentAccessChangeDate
    FROM #RoleAccessEvents AS e
    GROUP BY e.PersonFK, e.DomainFK, e.RoleFK
)
SELECT
    p.PersonNumber AS UserID,
    p.FullName,
    p.CompanyCd AS CompanyCode,
    p.CompanyName,
    login_row.UserName,
    CASE
        WHEN login_row.PersonFK IS NULL THEN N'No login record'
        WHEN login_row.UserEnabled = 1 THEN N'Enabled'
        ELSE N'Disabled'
    END AS LoginStatus,
    login_row.AccountCreatedDate,
    login_row.AccountModifiedDate,
    login_row.AccountModifiedBy,
    organization.Code AS DomainCode,
    organization.Name AS DomainName,
    assignment.SecurityRole,
    CASE
        WHEN assignment.RoleFK IS NULL THEN NULL
        WHEN assignment.IsDefaultRole = 1 THEN N'Yes'
        ELSE N'No'
    END AS DefaultRole,
    CASE
        WHEN assignment.RoleFK IS NULL THEN N'No current assignment in listed role set'
        WHEN assignment.BaseRoleIsActive = 1
         AND assignment.AppliedRoleIsActive = 1 THEN N'Active'
        ELSE N'Role definition inactive'
    END AS CurrentRoleAssignmentStatus,
    COALESCE(lifecycle.MostRecentGrantDate,
             assignment.AssignmentRecordCreatedDate) AS RoleGrantedDate,
    lifecycle.MostRecentRevokeDate AS PriorRoleRevocationDate,
    lifecycle.MostRecentAccessChangeDate,
    assignment.AssignmentRecordCreatedBy AS RoleOriginallyCreatedBy,
    assignment.AssignmentRecordModifiedDate,
    assignment.AssignmentRecordModifiedBy
FROM dbo.PERSON AS p
LEFT JOIN RankedLogin AS login_row
  ON login_row.PersonFK = p.PersonPK
 AND login_row.LoginNumber = 1
LEFT JOIN CurrentScopedAssignments AS assignment
  ON assignment.PersonFK = p.PersonPK
LEFT JOIN AccessLifecycle AS lifecycle
  ON lifecycle.PersonFK = assignment.PersonFK
 AND lifecycle.DomainFK = assignment.DomainFK
 AND lifecycle.RoleFK = assignment.RoleFK
LEFT JOIN dbo.ORGANIZATION AS organization
  ON organization.OrganizationPK = assignment.DomainFK
WHERE p.Active = 1
  AND p.Deleted = 0
  AND p.InternalInd = 1
ORDER BY p.PersonNumber, assignment.SecurityRole, organization.Code;

/* Result 3: actual access-state changes. */
;WITH RankedSubjectLogin AS
(
    SELECT
        ul.PersonFK,
        ul.UserName,
        ROW_NUMBER() OVER
        (
            PARTITION BY ul.PersonFK
            ORDER BY ul.UserEnabled DESC, ul.ModifiedDate DESC, ul.CreatedDate DESC
        ) AS LoginNumber
    FROM dbo.USERLOGIN AS ul
),
ActorLookup AS
(
    SELECT
        ul.UserName,
        MAX(p.FullName) AS ActorFullName
    FROM dbo.USERLOGIN AS ul
    LEFT JOIN dbo.PERSON AS p
      ON p.PersonPK = ul.PersonFK
    GROUP BY ul.UserName
)
SELECT
    subject.PersonNumber AS UserID,
    subject.FullName,
    subject_login.UserName,
    organization.Code AS DomainCode,
    organization.Name AS DomainName,
    e.SecurityRole,
    CASE WHEN e.IsDefaultRole = 1 THEN N'Yes' ELSE N'No' END AS DefaultRole,
    e.AccessEvent,
    e.AccessEventDate,
    e.ActionBy,
    actor.ActorFullName AS ActionByName,
    e.RawAuditAction,
    e.TxnID AS AuditTransactionID,
    e.OriginalAssignmentCreatedDate,
    e.OriginalAssignmentCreatedBy,
    e.AssignmentRecordModifiedDate,
    e.AssignmentRecordModifiedBy
FROM #RoleAccessEvents AS e
LEFT JOIN dbo.PERSON AS subject
  ON subject.PersonPK = e.PersonFK
LEFT JOIN RankedSubjectLogin AS subject_login
  ON subject_login.PersonFK = e.PersonFK
 AND subject_login.LoginNumber = 1
LEFT JOIN dbo.ORGANIZATION AS organization
  ON organization.OrganizationPK = e.DomainFK
LEFT JOIN ActorLookup AS actor
  ON actor.UserName = e.ActionBy
WHERE (@AuditStartDate IS NULL OR e.AccessEventDate >= @AuditStartDate)
  AND (@AuditEndDate IS NULL OR e.AccessEventDate < @AuditEndDate)
  AND (@IncludeDefaultLearner = 1 OR e.IsDefaultRole = 0)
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
ORDER BY e.AccessEventDate DESC, subject.PersonNumber, e.SecurityRole;

DROP TABLE IF EXISTS #RoleAccessEvents;
DROP TABLE IF EXISTS #ScopedRoles;
DROP TABLE IF EXISTS #WantedRoles;
