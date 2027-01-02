#!/usr/bin/env python3
"""The Sources screen's YouTube panel: connect with Google, what has been read, disconnect; and its Help.
Idempotent, anchor-checked, backs up first."""
import pathlib, shutil, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if "youtube_connect_begin" in s:
    sys.exit("already applied")
def rep(old, new):
    global s
    if s.count(old) != 1:
        sys.exit("ABORT, nothing written: an anchor matched %d times: %s" % (s.count(old), old[:90]))
    s = s.replace(old, new)
i = s.index("      function youtube(chans) {"); j = s.index('      dr.appendChild(el("h2", null, "Connected drives"));')
NEW = r'''      function youtube(chans) {
        var msg = el("p", "note"), url = document.createElement("input");
        yt.textContent = ""; yt.setAttribute("data-vc", "youtube"); yt.appendChild(el("h2", null, "YouTube"));
        yt.appendChild(el("p", null, "Your channel's videos, read from their captions. The channel's owner signs in with Google and gives permission. We read the list of your public videos and their captions, and nothing else."));
        var rows = el("div"); yt.appendChild(rows);
        authed(function (tk) { return call("/rest/v1/rpc/youtube_status", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (sr) {
          var st = {}; (sr.ok && Array.isArray(sr.data) ? sr.data : []).forEach(function (x) { st[x.source] = x; });
          chans.forEach(function (ch) {
            var x = st[ch.id] || {}, r = el("div", "conn"), t = el("div"), name = ch.config.channel_url.replace(/^https:\/\/(www\.)?/, "");
            t.appendChild(el("b", null, x.connected && x.channel_title ? x.channel_title + " (" + name + ")" : name));
            var line = !x.connected ? "Saved. Not connected, so nothing is read."
              : x.read + " of " + x.videos + (x.videos === 1 ? " video" : " videos") + " read" + (x.waiting ? ", " + x.waiting + " waiting" : "") + (x.no_captions ? ", " + x.no_captions + " with no captions" : "") + (x.not_public ? ", " + x.not_public + " private or unlisted and not read" : "") + (x.held ? ", " + x.held + " held" : "") + (x.other ? ", " + x.other + " could not be read" : "") + ".";
            t.appendChild(el("small", null, line));
            if (x.connected && x.made_by_youtube) t.appendChild(el("small", null, x.made_by_youtube + (x.made_by_youtube === 1 ? " transcript was" : " transcripts were") + " made by YouTube from the sound, not written by a person. They can mishear names and figures."));
            if (x.connected && x.waiting && x.day_used_up) t.appendChild(el("small", null, "Today's allowance from Google is used. The rest are read from tomorrow."));
            if (x.problem) t.appendChild(el("small", "bad", x.problem));
            r.appendChild(t);
            if (manage) {
              var acts = el("div");
              if (!x.connected || x.problem) {
                var cb = el("button", "btn", x.problem ? "Connect again" : "Connect with Google"); cb.type = "button"; cb.setAttribute("data-vc", "youtube-connect");
                if (x.can_connect === false) { cb.disabled = true; cb.title = "Not available yet"; }
                cb.addEventListener("click", function () { cb.disabled = true;
                  authed(function (tk) { return call("/rest/v1/rpc/youtube_connect_begin", { method: "POST", body: { p_source: ch.id } }, tk); }).then(function (b) {
                    if (b.ok && /^[0-9a-f]{64}$/.test(b.data || "")) { location.assign("/connect/youtube/go/" + b.data); return; }
                    cb.disabled = false; msg.textContent = fail(b, "That could not be started. Please try again."); msg.className = "note bad"; }); });
                acts.appendChild(cb);
              }
              if (x.connected) { var db = el("button", "linkish", "Disconnect"); db.type = "button"; db.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/rpc/youtube_disconnect", { method: "POST", body: { p_source: ch.id } }, tk); }).then(load); }); acts.appendChild(db); }
              else { var xb = el("button", "linkish", "Remove"); xb.type = "button"; xb.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/source?id=eq." + ch.id, { method: "DELETE" }, tk); }).then(load); }); acts.appendChild(xb); }
              r.appendChild(acts);
            }
            rows.appendChild(r);
          });
          if (chans.length && manage) rows.appendChild(el("p", "hint", "Google's page will say VeroContext can see, edit and delete your videos and captions. That is the only permission Google offers for reading captions. We only read: we change and delete nothing. Private and unlisted videos are never read. Disconnect at any time and we give the permission back."));
        });
        if (!manage) return;
        url.type = "url"; url.placeholder = "https://www.youtube.com/@yourchannel"; field(yt, "Channel address", url);
        var b = el("button", "btn", "Add channel"); b.type = "button"; yt.appendChild(b); yt.appendChild(msg);
        b.addEventListener("click", function () {
          var v = url.value.trim().replace(/^http:/, "https:").replace(/\/(videos|featured|about)?\/?$/, "");
          if (!/^https:\/\/(www\.)?youtube\.com\/(@[\w.-]+|channel\/[\w-]+|user\/[\w.-]+)$/.test(v)) { msg.textContent = "Give the channel's address, such as https://www.youtube.com/@yourchannel"; msg.className = "note bad"; return; }
          save(null, { kind: "youtube", config: { channel_url: v } }, msg, load);
        });
      }
'''
s = s[:i] + NEW + s[j:]
rep('''(chans.length ? chans.length + (chans.length === 1 ? " channel" : " channels") + " saved, not read yet" : "Not connected")''',
    '''(chans.length ? chans.length + (chans.length === 1 ? " channel" : " channels") + " saved, nothing read yet" : "Not connected")''')
rep('''       "Under YouTube, save your channel's address.",''',
    '''       "Under YouTube, save your channel's address, then press Connect with Google. Sign in with the Google account that owns the channel and grant access. You come back to this page and reading starts.",''')
rep('''       "Your YouTube channel is saved but its videos are not read yet."''',
    '''       "YouTube: we read the captions of your public videos, through Google, with the owner's permission. Private and unlisted videos are never read. A video with no captions cannot be read.",
       "Google's page says we can see, edit and delete your videos and captions. That is the only permission Google offers for reading captions. We only read. Disconnect at any time and the permission is given back.",
       "Captions written by a person are used when a video has them. Otherwise we use the ones YouTube made from the sound, which can mishear names and figures. The screen says how many are of that kind.",
       "Google limits how many transcripts can be read in a day, so a large channel is read over several days, newest first. Each transcript is screened like an uploaded file before it is kept.",
       "If you sign in as a different channel from the one saved, nothing is connected."''')
shutil.copy(P, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/app.js.before-youtube")
P.write_text(s); print("patched app.js")
