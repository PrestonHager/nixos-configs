# Homelab dashboard (Keycloak client `dashboard`): login through Keycloak,
# and only dashboard_admin members get a session. The app keeps no accounts,
# so there's nothing to clean up.

DASH_URL=https://dash.prestonhager.com
dash_me() { curl -sS -o /dev/null -w '%{http_code}' -b "$1" "$DASH_URL/api/me"; } # dash_me <jar>
export DASH_URL
export -f dash_me

check "health check answers" http_ok "$DASH_URL/healthz"
check "API without a session is 401" test "$(dash_me /dev/null)" = 401

dash_kc_uid=$(sso_user_id)
dash_gid=$(kc_admin GET "/groups?search=dashboard_admin&exact=true&briefRepresentation=true" \
  | jq -r '.[] | select(.name == "dashboard_admin") | .id')
dash_set_group() { kc_admin "$1" "/users/$dash_kc_uid/groups/$dash_gid" >/dev/null; } # PUT|DELETE

# In dashboard_admin: logged in and back on the dashboard.
dash_set_group PUT
sso_login "$DASH_URL/auth/login" "$SSO_TMP/dash1" || true
check "login lands back on the dashboard" test "$SSO_FINAL_URL" = "$DASH_URL/"
check "session works for the API" test "$(dash_me "$SSO_TMP/dash1")" = 200
check "API returns the user's name" \
  bash -c 'curl -sS -b "$0" "$DASH_URL/api/me" | jq -e ".name | length > 0"' "$SSO_TMP/dash1"

# Without dashboard_admin, fresh cookies: denied, no session.
dash_set_group DELETE
sso_login "$DASH_URL/auth/login" "$SSO_TMP/dash2" || true
check "non-member sees the denied page" body_has "dashboard_admin"
check "non-member gets no session" test "$(dash_me "$SSO_TMP/dash2")" = 401
dash_set_group PUT # back to the declared membership
