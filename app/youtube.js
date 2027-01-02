// Connecting a company's YouTube channel. The channel's owner is sent to Google, signs in there and grants access;
// Google sends them back here with a code, which this worker exchanges for the permission and hands to the database's
// vault. The browser never sees a token. Nothing is read here: the reading is a job on our own machine.
const APP = "https://app.verocontext.com", BACK = APP + "/connect/youtube/callback";
const SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl";           // the only scope Google accepts for reading a caption track
const page = (title, body, status = 200) => new Response(
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>${title} · VeroContext</title>` +
  `<body style="font:16px/1.6 system-ui,sans-serif;color:#102941;background:#FAF7F0;max-width:34em;margin:14vh auto;padding:0 1.2em"><h1 style="font-size:1.5em;margin:0 0 .5em">${title}</h1>${body}` +
  `<p style="margin-top:1.6em"><a href="${APP}/#/sources">Back to Sources</a></p></body></html>`,
  { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'" } });
const to = (u) => new Response(null, { status: 303, headers: { location: u, "cache-control": "no-store", "referrer-policy": "no-referrer" } });
const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function svc(env, cfg, fn, args) {
  try { const r = await fetch(cfg.SUPA + "/rest/v1/rpc/" + fn, { method: "POST", headers: { apikey: env.SUPABASE_SECRET, authorization: "Bearer " + env.SUPABASE_SECRET, "content-type": "application/json" }, body: JSON.stringify(args) }); return r.ok ? await r.json().catch(() => null) : null; }
  catch { return null; }
}
const yt = async (token, what, q) => { try { const r = await fetch("https://www.googleapis.com/youtube/v3/" + what + "?" + new URLSearchParams(q), { headers: { authorization: "Bearer " + token } }); return r.ok ? await r.json() : null; } catch { return null; } };
const drop = async (token) => { try { await fetch("https://oauth2.googleapis.com/revoke", { method: "POST", body: new URLSearchParams({ token }) }); } catch { /* nothing to do */ } };

// Which channel does the saved address name? @handle, channel/ID and user/NAME can be asked of Google; c/NAME cannot.
async function savedChannel(token, address) {
  const m = /youtube\.com\/(@[\w.-]+|channel\/([\w-]+)|user\/([\w.-]+)|c\/[\w.-]+)\/?$/.exec(address || "");
  if (!m) return { id: null };
  if (m[2]) return { id: m[2] };
  if (m[1].startsWith("c/")) return { id: null, custom: true };
  const d = await yt(token, "channels", m[3] ? { part: "id", forUsername: m[3] } : { part: "id", forHandle: m[1] });
  return { id: d && d.items && d.items[0] ? d.items[0].id : null };
}

export async function youtubeRoute(req, env, url, cfg) {
  const p = url.pathname;
  if (req.method !== "GET" || !p.startsWith("/connect/youtube/")) return null;
  const off = page("YouTube is not switched on yet", "<p>Nothing was connected.</p>", 503);
  let m = /^\/connect\/youtube\/go\/([0-9a-f]{64})$/.exec(p);
  if (m) {
    if (!env.GOOGLE_CLIENT_ID || !env.GOOGLE_CLIENT_SECRET) return off;
    const t = await svc(env, cfg, "youtube_connect_ticket", { p_state: m[1] });
    if (!t) return page("That link has expired", "<p>Go back to Sources and press Connect again.</p>", 410);
    return to("https://accounts.google.com/o/oauth2/v2/auth?" + new URLSearchParams({ client_id: env.GOOGLE_CLIENT_ID, redirect_uri: BACK, response_type: "code", scope: SCOPE, access_type: "offline", prompt: "consent", include_granted_scopes: "false", state: m[1] }));
  }
  if (p !== "/connect/youtube/callback") return null;
  if (!env.GOOGLE_CLIENT_ID || !env.GOOGLE_CLIENT_SECRET) return off;
  const state = url.searchParams.get("state") || "", code = url.searchParams.get("code") || "";
  if (url.searchParams.get("error")) return page("Nothing was connected", "<p>You did not grant access at Google, so nothing was connected and nothing will be read.</p>");
  if (!/^[0-9a-f]{64}$/.test(state) || !code) return page("That link is not right", "<p>Go back to Sources and press Connect again.</p>", 400);
  const t = await svc(env, cfg, "youtube_connect_ticket", { p_state: state });      // checked before the code is spent
  if (!t) return page("That link has expired", "<p>Go back to Sources and press Connect again.</p>", 410);
  let tok = null;
  try { const r = await fetch("https://oauth2.googleapis.com/token", { method: "POST", body: new URLSearchParams({ code, client_id: env.GOOGLE_CLIENT_ID, client_secret: env.GOOGLE_CLIENT_SECRET, redirect_uri: BACK, grant_type: "authorization_code" }) }); tok = r.ok ? await r.json() : null; } catch { tok = null; }
  if (!tok || !tok.access_token) return page("Google did not complete the sign-in", "<p>Nothing was connected. Please try again.</p>", 502);
  if (!tok.refresh_token || !String(tok.scope || "").split(" ").includes(SCOPE)) { await drop(tok.refresh_token || tok.access_token); return page("Nothing was connected", "<p>Google did not give the access that reading captions needs. Press Connect again and leave the box on Google's page ticked.</p>"); }
  const mine = await yt(tok.access_token, "channels", { part: "id,snippet,contentDetails", mine: "true" }), ch = mine && mine.items && mine.items[0];
  if (!ch) { await drop(tok.refresh_token); return page("Nothing was connected", "<p>The Google account you chose has no YouTube channel. Sign in with the account that owns the channel.</p>"); }
  const want = await savedChannel(tok.access_token, t.channel_url);
  if (want.custom) { await drop(tok.refresh_token); return page("Nothing was connected", "<p>The saved address is an old-style custom address, which Google cannot match to a channel. Remove it on Sources, save the channel's @handle address, and connect again.</p>"); }
  if (!want.id || want.id !== ch.id) {                                               // the wrong channel: the permission is given straight back
    await drop(tok.refresh_token);
    return page("That is a different channel", `<p>You signed in as the channel <b>${esc(ch.snippet && ch.snippet.title)}</b>, which is not the channel saved on Sources. Nothing was connected and the access was given back to Google.</p><p>Sign in with the Google account that owns the saved channel, or save this channel's address instead.</p>`);
  }
  const done = await svc(env, cfg, "youtube_connect_finish", { p_state: state, p_refresh: tok.refresh_token, p_channel_id: ch.id, p_channel_title: (ch.snippet && ch.snippet.title) || "", p_uploads: (((ch.contentDetails || {}).relatedPlaylists) || {}).uploads || "", p_scope: tok.scope || "" });
  if (!done || !done.ok) { await drop(tok.refresh_token); return page("Nothing was connected", "<p>That took too long or was already used. Go back to Sources and press Connect again.</p>", 410); }
  return to(APP + "/#/sources");
}
