// Admin page: every setting of the video maker. Saved in Supabase app_settings ("admin_settings");
// the GitHub jobs read it before making or posting anything.
(() => {
  const btn = document.createElement("button"); btn.textContent = "Admin"; btn.id = "adminBtn";
  $("genBtn").before(btn);
  const box = document.createElement("section"); box.id = "admin"; box.hidden = true; $("app").append(box);
  const css = document.createElement("style");
  css.textContent = `
  #admin{max-width:720px;margin:0 auto;padding:16px 16px 110px;display:grid;gap:12px}
  #admin .tabs{display:flex;gap:6px;overflow-x:auto;padding:2px 0 6px}
  #admin .tabs button{white-space:nowrap} #admin .tabs .active{background:var(--text);color:#111;border-color:var(--text)}
  #admin [data-pane]{display:grid;gap:12px}
  #admin h2{font-size:18px;margin:12px 0 0}
  #admin .key{display:grid;gap:10px;grid-template-columns:1fr auto;align-items:end;padding-bottom:14px}
  #admin .key small{grid-column:1/-1}
  #admin .key div{display:flex;gap:8px}
  #admin .p{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;display:grid;gap:14px}
  #admin label{font-size:14px;color:var(--text)}
  #admin small{color:var(--muted);font-size:13px;line-height:1.45}
  #admin label.t{display:flex;align-items:center;gap:10px;min-height:32px;cursor:pointer}
  #admin input[type=checkbox]{width:20px;height:20px;flex:none;accent-color:var(--accent);margin:0}
  #admin input[type=color]{height:42px;padding:4px}
  #admin input[type=time]{width:135px;color-scheme:dark}
  #admin select{font:inherit;background:#0f1218;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px 10px;width:100%}
  #admin .g{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));align-items:end}
  #admin .s{display:flex;justify-content:space-between;align-items:center;gap:12px}
  #admin summary{cursor:pointer;font-size:14px;color:var(--muted);padding:4px 0}
  #admin details>div{display:grid;gap:12px;padding-top:10px}
  #admin .warn{color:var(--warn);font-size:14px;line-height:1.5}
  #admin .bar{position:fixed;left:0;right:0;bottom:0;background:rgba(15,17,21,.96);border-top:1px solid var(--line);padding:12px 16px;display:flex;gap:10px;justify-content:center;align-items:center;z-index:6}
  #admin a{color:var(--accent)} #admin .up{font-size:14px;line-height:1.7}
  #toast{z-index:9;bottom:80px}`;
  document.head.append(css);

  const VOICES = [["en-US-AndrewMultilingualNeural", "Andrew (US man, warm)"], ["en-US-BrianMultilingualNeural", "Brian (US man, casual)"],
    ["en-US-AvaMultilingualNeural", "Ava (US woman, lively)"], ["en-US-EmmaMultilingualNeural", "Emma (US woman, clear)"],
    ["en-GB-RyanNeural", "Ryan (British man)"], ["en-GB-SoniaNeural", "Sonia (British woman)"]];
  const NUM = {
    target_seconds: ["Video length (seconds)", 15, 60, 1], seconds_per_shot: ["Seconds per clip", 1.5, 6, .1],
    voice_speed: ["Voice speed (% faster)", -20, 50, 1], music_volume: ["Music volume (0 is off, 0.5 is loud)", 0, .5, .01],
    ai_people_per_video: ["AI-made people per video", 0, 5, 1], caption_size: ["Caption size", 60, 160, 1],
    caption_words: ["Caption words at a time", 1, 5, 1], caption_height: ["Caption height from the bottom", 200, 1200, 10],
    min_hook_score: ["Lowest hook score allowed (1 to 10)", 1, 10, 1], min_fun_score: ["Lowest fun score allowed (1 to 10)", 1, 10, 1],
    review_rewrites: ["Rewrites before a topic is dropped", 0, 4, 1], slots_ahead: ["Days to prepare ahead", 1, 3, 1], daily_limit: ["Most videos a day (2 or 3)", 2, 3, 1] };
  const PLAT = [["youtube", "YouTube"], ["tiktok", "TikTok (draft in your app)"], ["instagram", "Instagram"], ["facebook", "Facebook"]];
  const KEYS = [["GH_TOKEN", "GitHub token", "Starts the jobs when you press a button here.", "https://github.com/settings/personal-access-tokens"],
    ["GEMINI_API_KEY", "Google Gemini key", "Writes and checks the scripts.", "https://aistudio.google.com/apikey"],
    ["PIXABAY_API_KEY", "Pixabay key", "Finds the video clips.", "https://pixabay.com/api/docs/"],
    ["POLLINATIONS_API_KEY", "Pollinations key", "Makes the AI people pictures.", "https://enter.pollinations.ai"],
    ["PEXELS_API_KEY", "Pexels key (optional)", "Extra video clips.", "https://www.pexels.com/api/"],
    ["YOUTUBE_CLIENT_ID", "YouTube client ID", "Lets the app upload to YouTube.", "https://console.cloud.google.com/auth/clients"],
    ["YOUTUBE_CLIENT_SECRET", "YouTube client secret", "Goes with the client ID above.", "https://console.cloud.google.com/auth/clients"],
    ["YOUTUBE_REFRESH_TOKEN", "YouTube refresh token", "The sign-in to your channel.", ""],
    ["TIKTOK_CLIENT_KEY", "TikTok client key", "After changing it, press Connect TikTok.", "https://developers.tiktok.com/apps"],
    ["TIKTOK_CLIENT_SECRET", "TikTok client secret", "Goes with the client key above.", "https://developers.tiktok.com/apps"]];
  const PANES = [["posting", "Posting"], ["series", "Series"], ["style", "Video style"], ["writing", "Writing"], ["keys", "Keys and tokens"]];
  let pane = "posting", keys = {};
  let open = false, base = null, saved = {}, reports = {}, series = [], dirty = false;

  const num = (s, n) => { const [l, a, b, st] = NUM[n]; return `<label>${l}<input type="number" data-n="${n}" min="${a}" max="${b}" step="${st}" value="${esc(s[n])}" required></label>`; };
  const flag = (s, n, l) => `<label class="t"><input type="checkbox" data-b="${n}" ${s[n] ? "checked" : ""}> ${l}</label>`;
  const report = (k) => { const r = reports["report_" + k]; if (!r) return "";
    const d = new Date(r.at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    return r.ok ? `<small>Last video made ${esc(d)}</small>` : `<small class="bad">Failed ${esc(d)}: ${esc(r.error)}</small>`; };

  const seriesCard = (c) => `<div class="p" data-series="${esc(c.key)}">
    <div class="s"><label class="t"><input type="checkbox" data-f="on" ${c.on ? "checked" : ""}> <b>${esc(c.series || "New series")}</b></label>
      <input type="time" data-f="time" aria-label="Daily time, US Eastern" value="${esc(c.time)}"></div>
    ${report(c.key)}
    ${c.ai_video ? `<small>AI comedy clip. Needs billing on your Google key; without it, a normal video is made instead.</small>` : ""}
    <details ${c.fresh ? "open" : ""}><summary>Edit topics and style</summary><div>
      <label>Series name<input data-f="series" maxlength="60" value="${esc(c.series)}"></label>
      <label>What it is about<textarea data-f="niche" maxlength="600" rows="3">${esc(c.niche)}</textarea></label>
      <label>How each video is told<textarea data-f="format" maxlength="1200" rows="4">${esc(c.format)}</textarea></label>
      <label>Hashtag<input data-f="hashtag" maxlength="40" value="${esc(c.hashtag)}"></label>
      ${c.ai_video ? "" : `<label>Your own topics, one per line (used first)<textarea data-f="topics" rows="3">${esc((c.topics || []).join("\n"))}</textarea></label>`}
      ${c.key.startsWith("own_") ? `<button class="danger" data-del="${esc(c.key)}">Delete this series</button>` : ""}
    </div></details></div>`;

  function readSeries() {
    return series.map(c => {
      const el = box.querySelector(`[data-series="${c.key}"]`), v = (f) => el.querySelector(`[data-f="${f}"]`);
      const out = { ...c, on: v("on").checked, time: v("time").value };
      ["series", "niche", "format", "hashtag"].forEach(f => out[f] = v(f).value.trim());
      if (v("topics")) out.topics = v("topics").value.split("\n").map(t => t.trim()).filter(Boolean);
      return out;
    });
  }
  function readSettings() {
    const s = {};
    box.querySelectorAll("[data-n]").forEach(i => s[i.dataset.n] = i.value === "" ? null : +i.value);
    box.querySelectorAll("[data-b]").forEach(i => s[i.dataset.b] = i.checked);
    box.querySelectorAll("[data-x]").forEach(i => s[i.dataset.x] = i.value.trim());
    s.caption_color = $("capColor").value.slice(1).toUpperCase();
    s.platforms = [...box.querySelectorAll("[data-p]:checked")].map(i => i.dataset.p);
    return s;
  }
  // Only what differs from the built-in settings is saved.
  function changes() {
    const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), s = readSettings(), out = { paused: $("paused").checked, settings: {}, series: {} };
    for (const k in s) if (!same(s[k], base.settings[k])) out.settings[k] = s[k];
    for (const c of readSeries()) {
      const b = base.series.find(x => x.key === c.key), d = {};
      for (const f of ["on", "time", "series", "niche", "format", "hashtag"]) if (!b || c[f] !== b[f]) d[f] = c[f];
      if (c.topics && c.topics.length) d.topics = c.topics;
      if (Object.keys(d).length) out.series[c.key] = d;
    }
    return out;
  }
  function problems() {
    const bad = [], note = [], on = readSeries().filter(c => c.on);
    box.querySelectorAll("[data-n]").forEach(i => { if (!i.checkValidity()) bad.push(`"${NUM[i.dataset.n][0]}" must be between ${i.min} and ${i.max}.`); });
    if (!readSettings().platforms.length) bad.push("Tick at least one platform.");
    if (on.some(c => !c.time)) bad.push("Every series that is on needs a time.");
    readSeries().forEach(c => { if (!c.series || !c.niche) bad.push("Every series needs a name and a description of what it is about."); });
    const t = on.filter(c => c.time).map(c => +c.time.slice(0, 2) * 60 + +c.time.slice(3)).sort((a, b) => a - b);
    const gap = t.length > 1 ? Math.min(...t.map((x, i) => i ? x - t[i - 1] : t[0] + 1440 - t[t.length - 1])) : 1440;
    if ($("paused").checked) note.push("Daily videos are paused."); else if (!on.length) note.push("No series is on, so no daily videos will be made.");
    const most = readSettings().daily_limit;
    if (on.length > most) note.push(`${on.length} series are on, but at most ${most} videos go out a day, so the series take turns.`);
    if (gap < 180) note.push("Some times are less than 3 hours apart. Spreading them out is safer.");
    $("adminWarn").innerHTML = [...new Set([...bad, ...note])].map(esc).join("<br>");
    $("adminSave").disabled = bad.length > 0; return bad;
  }

  function draw() {
    const s = { daily_limit: 3, ...base.settings, ...saved.settings };
    const voices = VOICES.some(v => v[0] === s.voice) ? VOICES : [[s.voice, s.voice], ...VOICES];
    const next = videos.filter(v => new Date(v.script?.publish_at || 0) > new Date() && v.results?.youtube?.ok).sort((a, b) => a.script.publish_at < b.script.publish_at ? -1 : 1);
    const when = (d) => new Date(d).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", hour: "numeric", minute: "2-digit" });
    box.innerHTML = `
    <div class="tabs">${PANES.map(([k, l]) => `<button data-go="${k}">${l}</button>`).join("")}</div>
    <div data-pane="posting"><h2>Posting</h2><div class="p">
      <label class="t"><input type="checkbox" id="paused" ${saved.paused ? "checked" : ""}> Pause all daily videos</label>
      ${flag(s, "auto_post", "Post automatically")}<small>Untick to approve each video yourself under To review.</small>
      <div class="g">${PLAT.map(([k, l]) => `<label class="t"><input type="checkbox" data-p="${k}" ${s.platforms.includes(k) ? "checked" : ""}> ${l}</label>`).join("")}</div>
      <small>Instagram and Facebook work only after they are connected.</small>
      <div class="g">${num(s, "daily_limit")}${num(s, "slots_ahead")}</div>
      <small>The daily limit covers everything, including videos you start yourself. Videos already scheduled stay as they are.</small></div>
    <h2>Make a video now</h2><div class="p"><div class="g">
      <label>Series<select id="nowKey">${nowOptions()}</select></label>
      <label>Topic (optional)<input id="nowTopic" maxlength="300" placeholder="Leave empty and the AI picks one"></label></div>
      <button id="nowBtn">Make video</button><small>It goes out straight away if today has room under the daily limit, otherwise on the next day with room. Wait for one to finish before starting another. Save your changes first.</small></div>
    <h2>Coming up on YouTube</h2><div class="p up">${next.map(v => `<div>${esc(when(v.script.publish_at))} ET: <a href="https://studio.youtube.com/video/${encodeURIComponent(v.results.youtube.id || "")}/edit" target="_blank" rel="noopener">${esc(v.title)}</a></div>`).join("") || "Nothing scheduled yet."}
      <small>These keep their time when you change settings. Open one to change or delete it in YouTube Studio.</small></div>
    </div><div data-pane="series"><h2>Series and daily times (US Eastern)</h2>${series.map(seriesCard).join("")}<button id="addSeries">+ Add a series</button>
    </div><div data-pane="style"><h2>Video style</h2><div class="p"><div class="g">
      <label>Voice<select data-x="voice">${voices.map(([v, l]) => `<option value="${esc(v)}" ${v === s.voice ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      ${["voice_speed", "target_seconds", "seconds_per_shot", "ai_people_per_video", "music_volume", "caption_size", "caption_words", "caption_height"].map(n => num(s, n)).join("")}
      <label>Highlight colour<input type="color" id="capColor" value="#${esc(s.caption_color.toLowerCase())}"></label></div></div>
    </div><div data-pane="writing"><h2>Writing and quality</h2><div class="p">
      <label>Extra instructions for the AI writer<textarea data-x="house_rules" maxlength="1500" rows="4" placeholder="For example: use more humour. Avoid space topics.">${esc(s.house_rules)}</textarea></label>
      <label>Who the videos are for<textarea data-x="audience" maxlength="300" rows="2">${esc(s.audience)}</textarea></label>
      <div class="g">${["min_hook_score", "min_fun_score", "review_rewrites"].map(n => num(s, n)).join("")}</div>
      ${flag(s, "check_footage", "AI checks that every clip fits and is family-friendly")}
      <small>The rules that keep videos suitable for under-18s are always on.</small></div>
    <button id="resetAll" class="danger">Reset everything to the original settings</button></div>
    <div data-pane="keys"><h2>Keys and tokens</h2>
      <small>Paste a new key and press Save. A saved key is used from the next job on, and is never shown again, not even to you. Remove goes back to the key set up originally in GitHub or Supabase.</small>
      <div class="p">${KEYS.map(keyRow).join("")}</div>
      <small>The Supabase service key can't be changed here, because the app needs it to read this page. It stays in GitHub.</small></div>
    <div class="warn" id="adminWarn" role="status"></div>
    <div class="bar"><button class="primary" id="adminSave">Save changes</button></div>`;
    problems(); go(pane);
  }
  function go(k) {
    pane = k;
    box.querySelectorAll("[data-pane]").forEach(d => d.hidden = d.dataset.pane !== k);
    box.querySelectorAll("[data-go]").forEach(b => b.classList.toggle("active", b.dataset.go === k));
    box.querySelector(".bar").hidden = $("adminWarn").hidden = k === "keys";
  }
  const keyState = (k) => keys[k] ? "Saved here " + new Date(keys[k]).toLocaleDateString() + "." : "Using the original key, if one was set up.";
  function keyRow([k, l, what, url]) {
    return `<div class="key" data-key="${k}"><label>${l}<input type="password" autocomplete="new-password" spellcheck="false" placeholder="Paste a new key"></label>
      <div><button data-savekey="${k}">Save</button><button class="danger" data-rmkey="${k}" ${keys[k] ? "" : "hidden"}>Remove</button></div>
      <small>${what} <span>${esc(keyState(k))}</span>${url ? ` <a href="${url}" target="_blank" rel="noopener">Get a key</a>` : ""}</small></div>`;
  }
  async function setKey(k, value, button) {
    const row = box.querySelector(`[data-key="${k}"]`); button.disabled = true;
    const { error } = await sb.rpc("save_app_key", { p_name: k, p_value: value });
    button.disabled = false;
    if (error) return toast("Not saved: " + (/schema cache|does not exist/i.test(error.message) ? "run the setup SQL in Supabase first." : error.message), 7000);
    if (value) keys[k] = new Date().toISOString(); else delete keys[k];
    row.querySelector("input").value = ""; row.querySelector("span").textContent = keyState(k); row.querySelector("[data-rmkey]").hidden = !value;
    toast(value ? "Key saved." : "Back to the original key.");
  }
  const nowOptions = () => `<option value="missing">Fill all empty daily slots</option>` + series.filter(c => !c.fresh).map(c => `<option value="${esc(c.key)}">${esc(c.series)}</option>`).join("");
  function merge() {
    const p = saved.series || {};
    series = base.series.map(c => ({ ...c, ...p[c.key] }));
    for (const k in p) if (k.startsWith("own_")) series.push({ key: k, on: false, time: "", series: "", niche: "", format: "", hashtag: "", ...p[k] });
  }
  async function put(key, value) {
    const { error } = await sb.from("app_settings").upsert({ key, value: JSON.stringify(value) });
    if (error) throw new Error(/row-level|permission/i.test(error.message) ? "Supabase has not been set up for the admin page yet (run the SQL once)." : error.message);
  }
  async function save(value, msg, again) {
    try { await put("admin_settings", value); saved = value; dirty = false; merge(); if (again) draw(); else $("nowKey").innerHTML = nowOptions(); toast(msg); } catch (e) { toast("Not saved: " + e.message, 7000); }
  }
  // Keeps unsaved edits on screen when the page is redrawn.
  function redraw(change) { const c = changes(), shown = [...box.querySelectorAll("details[open]")].map(d => d.closest("[data-series]").dataset.series); series = readSeries(); change(); const keep = saved; saved = c; draw(); saved = keep; dirty = true;
    shown.forEach(k => box.querySelector(`[data-series="${k}"] details`)?.setAttribute("open", "")); }

  box.addEventListener("input", (e) => { if (e.target.closest("[data-key]")) return; if (!["nowKey", "nowTopic"].includes(e.target.id)) dirty = true; problems(); });
  box.addEventListener("click", async (e) => {
    const t = e.target;
    if (t.dataset.go) return go(t.dataset.go);
    if (t.dataset.savekey) { const v = t.closest(".key").querySelector("input").value.trim(); return v ? setKey(t.dataset.savekey, v, t) : toast("Paste a key first."); }
    if (t.dataset.rmkey) { if (confirm("Remove this saved key and go back to the original one?")) setKey(t.dataset.rmkey, "", t); return; }
    if (t.dataset.del) { if (confirm("Delete this series?")) redraw(() => series = series.filter(c => c.key !== t.dataset.del)); return; }
    if (t.id === "addSeries") { redraw(() => series.push({ key: "own_" + Date.now().toString(36), fresh: true, on: true, time: "", series: "", niche: "", format: "", hashtag: "", topics: [] }));
      const l = box.querySelectorAll("[data-series]"); l[l.length - 1].querySelector('[data-f="series"]').focus(); }
    if (t.id === "adminSave" && !problems().length) { t.disabled = true; await save(changes(), "Saved. The next job uses these settings."); t.disabled = false; }
    if (t.id === "resetAll" && confirm("Reset every setting? Series you added will be deleted.")) await save({ paused: saved.paused || false, settings: {}, series: {} }, "Everything is back to the original settings.", true);
    if (t.id === "nowBtn") {
      if (dirty) return toast("Save your changes first.");
      t.disabled = true;
      try { await put("make_now", { key: $("nowKey").value, topic: $("nowTopic").value.trim(), at: new Date().toISOString() });
        await runWorkflow("generate.yml"); toast("Started. It takes about 10 minutes.", 6000); } catch (x) { toast(x.message, 7000); }
      t.disabled = false;
    }
  });
  addEventListener("beforeunload", (e) => { if (open && dirty) e.preventDefault(); });
  const show = (on) => { open = on; box.hidden = !on; $("tabs").hidden = on; $("list").hidden = on; btn.textContent = on ? "Back to videos" : "Admin"; };
  btn.onclick = async () => {
    if (open) { if (dirty && !confirm("Leave without saving your changes?")) return; dirty = false; return show(false); }
    const { data, error } = await sb.from("app_settings").select("key,value").neq("key", "tiktok_client_key");
    if (error) return toast("Could not load the settings: " + error.message, 6000);
    const all = {}; data.forEach(r => { try { all[r.key] = JSON.parse(r.value); } catch (_) {} });
    if (!all.app_defaults) return toast("The settings appear here after the next daily job has run.", 6000);
    base = all.app_defaults; saved = all.admin_settings || {}; reports = all; dirty = false;
    const k = await sb.rpc("list_app_keys"); keys = Object.fromEntries((k.data || []).map(r => [r.name, r.saved_at]));
    await load(); merge(); draw(); show(true);
  };
})();
