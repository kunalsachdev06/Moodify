import os
import time
import unittest
from unittest.mock import patch, Mock
from urllib.parse import parse_qs, urlparse

os.environ.update(SPOTIFY_CLIENT_ID="test-client", SPOTIFY_CLIENT_SECRET="test-private",
                  GEMINI_API_KEY="test-gemini", FLASK_SECRET_KEY="unit-test-only-" * 4,
                  REDIRECT_URI="http://127.0.0.1:5000/callback", FLASK_ENV="development")
from backend import app as moodify

TRACK = "A" * 22
PLAYLIST = "B" * 22

class AppTests(unittest.TestCase):
    def setUp(self):
        moodify.app.config["TESTING"] = True
        self.client = moodify.app.test_client()
    def login(self):
        result = self.client.get("/login")
        state = parse_qs(urlparse(result.location).query)["state"][0]
        with patch.object(moodify, "token_request", return_value={"access_token":"fake-access", "refresh_token":"fake-refresh", "expires_in":3600}):
            response = self.client.get("/callback", query_string={"code":"fake-code","state":state})
        self.assertEqual(response.status_code,302)
        return state
    def csrf(self):
        with self.client.session_transaction() as s:
            return s["csrf"]
    def test_landing_health_assets(self):
        self.assertEqual(self.client.get("/health").json, {"status":"ok", "configured":True})
        response = self.client.get("/")
        self.assertIn(b"Connect with Spotify",response.data)
        self.assertIn("frame-ancestors 'none'",response.headers["Content-Security-Policy"])
        for path in ("/static/css/style.css", "/static/js/mood.js"):
            with self.client.get(path) as res: self.assertEqual(res.status_code,200)
    def test_unconfigured_setup(self):
        with patch.object(moodify,"GEMINI_KEY",""):
            self.assertFalse(self.client.get("/health").json["configured"])
            self.assertEqual(self.client.get("/login").status_code,503)
    def test_login_and_encrypted_cookie(self):
        state = self.login()
        self.assertIn(b"What's your",self.client.get("/mood").data)
        with self.client.session_transaction() as s:
            self.assertNotIn("fake-access",s["tokens"])
            self.assertNotIn("fake-refresh",s["tokens"])
        self.assertEqual(self.client.get("/callback",query_string={"code":"replay","state":state}).status_code,400)
    def test_state_reject(self):
        self.client.get("/login")
        self.assertEqual(self.client.get("/callback?code=x&state=wrong").status_code,400)
        self.assertEqual(self.client.get("/callback?code=x").status_code,400)
    def test_cancelled_login(self):
        state = parse_qs(urlparse(self.client.get("/login").location).query)["state"][0]
        self.assertEqual(self.client.get("/callback",query_string={"error":"access_denied","state":state}).status_code,400)
    def test_no_debug_or_unauthorized_access(self):
        self.assertEqual(self.client.get("/debug/session").status_code,404)
        self.assertEqual(self.client.get("/debug/oauth-states").status_code,404)
        self.assertEqual(self.client.get("/api/recommendations?mood=chill").status_code,401)
        self.assertEqual(self.client.get("/mood").status_code,302)
    def test_refresh(self):
        self.login()
        with self.client.session_transaction() as s:
            import json
            s["tokens"] = moodify.cipher.encrypt(json.dumps({"access":"old","refresh":"r","expires":time.time()-20}).encode()).decode()
        with patch.object(moodify,"token_request",return_value={"access_token":"new","expires_in":3600}) as refresh:
            self.assertEqual(self.client.get("/mood").status_code,200)
            refresh.assert_called_once_with({"grant_type":"refresh_token","refresh_token":"r"})
    def test_classification_and_recommendations(self):
        self.login()
        response = Mock()
        response.json.return_value={"candidates":[{"content":{"parts":[{"text":'{"genres":["ambient","lo-fi","unsupported"]}'}]}}]}
        with patch.object(moodify.requests,"post",return_value=response) as ai, patch.object(moodify,"spotify",return_value={"tracks":{"items":[{"id":TRACK,"name":"Mock track","artists":[{"name":"Mock artist"}],"album":{"name":"Mock album"}}]}}) as sp:
            result = self.client.get("/api/recommendations?mood=focus")
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json["source"],"Gemini mood match")
            self.assertEqual(len(result.json["tracks"]),1)
            self.assertEqual(sp.call_count,2)
            self.assertEqual(sp.call_args_list[0].args[1],"/search")
            self.assertIn("genre:",sp.call_args_list[0].kwargs["params"]["q"])
            self.assertNotIn("Mock artist",str(ai.call_args.kwargs["json"]))
    def test_keyword_fallback_and_validation(self):
        self.login()
        with patch.object(moodify.requests,"post",side_effect=moodify.requests.RequestException):
            self.assertEqual(moodify.genre_match("rainy day")[0],["acoustic","jazz"])
        self.assertEqual(self.client.get("/api/recommendations?mood=").status_code,400)
    def test_save_private_playlist_and_csrf(self):
        self.login()
        payload={"mood":"focus","track_ids":[TRACK]}
        self.assertEqual(self.client.post("/api/create_playlist",json=payload).status_code,403)
        with patch.object(moodify,"spotify",side_effect=[{"id":PLAYLIST},{"snapshot_id":"mock"}]) as sp:
            res=self.client.post("/api/create_playlist",json=payload,headers={"X-CSRF-Token":self.csrf()})
            self.assertEqual(res.status_code,200)
            self.assertEqual(sp.call_args_list[0].args[1],"/me/playlists")
            self.assertFalse(sp.call_args_list[0].kwargs["json"]["public"])
            self.assertEqual(sp.call_args_list[1].args[1],"/playlists/"+PLAYLIST+"/items")
            self.assertEqual(sp.call_args_list[1].kwargs["json"]["uris"],["spotify:track:"+TRACK])
    def test_partial_playlist_failure(self):
        self.login()
        with patch.object(moodify,"spotify",side_effect=[{"id":PLAYLIST},moodify.ServiceError("failed")]):
            res=self.client.post("/api/create_playlist",json={"mood":"focus","track_ids":[TRACK]},headers={"X-CSRF-Token":self.csrf()})
            self.assertEqual(res.status_code,502)
            self.assertIn(PLAYLIST,res.json["url"])
    def test_logout(self):
        self.login()
        self.assertEqual(self.client.post("/logout").status_code,403)
        self.assertEqual(self.client.post("/logout",data={"csrf":self.csrf()}).status_code,302)
        self.assertEqual(self.client.get("/mood").status_code,302)
