/**
 * A cookie that the backend sets next to the real (HttpOnly, /api-only) refresh cookie. It only
 * says that signing in is probably not necessary; it opens nothing by itself.
 */
export const SESSION_HINT = "ops_session";
