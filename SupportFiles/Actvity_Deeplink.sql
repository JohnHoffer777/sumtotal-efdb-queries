SELECT
    TBL_TMX_ACTIVITY.ActivityName      AS ActivityName,
    TBL_TMX_ACTIVITY.Code              AS ActivityCode,

    'https://tenant.sumtotal.host/rcore/c/pillarRedirect?isDeepLink=1&relyingParty=LM&url=' +
    REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(
        'https://tenant.sumtotal.host/learning/core/activitydetails/ViewActivityDetails?UserMode=0&ActivityId='
        + CAST(TBL_TMX_ACTIVITY.Activity_PK AS varchar(20))
        + '&ClassUnderStruct=False'
        + '&CallerUrl=/learning/learner/Home/GoToPortal?key=0'
        + '&SearchCallerID=2'
    , '%', '%25')
    , ':', '%3A')
    , '/', '%2F')
    , '?', '%3F')
    , '=', '%3D')
    , '&', '%26')
    , ' ', '%20')
    , '#', '%23')                      AS DeepLink

FROM TBL_TMX_ACTIVITY
WHERE TBL_TMX_ACTIVITY.Activity_PK IS NOT NULL
ORDER BY TBL_TMX_ACTIVITY.ActivityName;
