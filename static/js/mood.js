"use strict";
const $ = id => document.getElementById(id);
let current = null;
let saving = false;
const moodInput = $("moodInput");
const status = $("status");
function link(url, label) {
  const a = document.createElement("a");
  if (!/^https:\/\/open\.spotify\.com\/(track|playlist)\/[A-Za-z0-9]{22}$/.test(url)) return null;
  a.href = url; a.textContent = label; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
function setStatus(message) { status.textContent = message; }
for (const button of document.querySelectorAll("[data-mood]")) {
  button.addEventListener("click", () => { moodInput.value = button.dataset.mood; moodInput.focus(); });
}
$("surprise").addEventListener("click", () => {
  const choices = ["cozy coffee shop", "nostalgic 90s throwback", "happy dance floor", "late night focus", "chill rainy evening"];
  moodInput.value = choices[Math.floor(Math.random() * choices.length)];
  moodInput.focus();
});
$("moodForm").addEventListener("submit", async event => {
  event.preventDefault();
  if (saving) return;
  const mood = moodInput.value.trim();
  if (!mood) { setStatus("Describe your mood first."); return; }
  current = null; $("results").hidden = true; $("saveResult").replaceChildren();
  $("generate").disabled = true; setStatus("Finding tracks for your mood…");
  try {
    const response = await fetch("/api/recommendations?" + new URLSearchParams({mood}), {headers: {Accept: "application/json"}});
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Unable to find tracks.");
    if (!data.tracks.length) { setStatus("No tracks matched. Try describing a different mood."); return; }
    current = data;
    $("playlistTitle").textContent = mood;
    $("matchSource").textContent = data.source;
    $("genres").textContent = data.genres.join(" · ");
    const items = data.tracks.map(track => {
      const li = document.createElement("li"); const copy = document.createElement("div"); const name = document.createElement("strong");
      name.textContent = track.name; const meta = document.createElement("small"); meta.textContent = [track.artists, track.album].filter(Boolean).join(" · ");
      copy.append(name, meta); li.append(copy);
      const a = link(track.url, "Listen ↗"); if (a) li.append(a); return li;
    });
    $("tracks").replaceChildren(...items); $("save").disabled = false; $("results").hidden = false;
    setStatus("");
  } catch (error) { setStatus(error.message || "Unable to connect. Try again."); }
  finally { $("generate").disabled = false; }
});
$("save").addEventListener("click", async () => {
  if (!current || saving) return;
  saving = true; $("save").disabled = true; $("generate").disabled = true;
  const output = $("saveResult"); output.textContent = "Creating your private playlist…";
  try {
    const response = await fetch("/api/create_playlist", {
      method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content},
      body: JSON.stringify({mood: current.mood, track_ids: current.tracks.map(track => track.id)})
    });
    const data = await response.json(); output.textContent = data.message || data.error || "Please check Spotify.";
    const a = link(data.url, "Open playlist ↗"); if (a) { output.append(document.createTextNode(" ")); output.append(a); }
    if (!response.ok && !data.url) $("save").disabled = false;
  } catch (error) { output.textContent = "The outcome is unknown. Check your Spotify library before retrying."; }
  finally { saving = false; $("generate").disabled = false; }
});
