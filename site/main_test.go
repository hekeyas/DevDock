package main

import (
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPublicFiles(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(serveSite))
	defer s.Close()
	for path, mime := range map[string]string{
		"/": "text/html", "/index.html": "text/html",
		"/site.js": "text/javascript", "/site.css": "text/css",
		"/icons.svg": "image/svg+xml", "/mark.svg": "image/svg+xml",
	} {
		for _, method := range []string{http.MethodGet, http.MethodHead} {
			req, err := http.NewRequest(method, s.URL+path, nil)
			if err != nil {
				t.Fatal(err)
			}
			res, err := s.Client().Do(req)
			if err != nil {
				t.Fatal(err)
			}
			body, err := io.ReadAll(res.Body)
			res.Body.Close()
			if err != nil {
				t.Fatal(err)
			}
			if res.StatusCode != 200 || !strings.HasPrefix(res.Header.Get("Content-Type"), mime) || (len(body) == 0) != (method == http.MethodHead) {
				t.Errorf("%s %s: %s, %s, %d bytes", method, path, res.Status, res.Header.Get("Content-Type"), len(body))
			}
			if !strings.Contains(res.Header.Get("Content-Security-Policy"), "default-src 'none'") || res.Header.Get("X-Content-Type-Options") != "nosniff" {
				t.Errorf("%s %s: missing site headers", method, path)
			}
		}
	}
}

func TestReadOnly(t *testing.T) {
	for _, tc := range []struct {
		method, path, body string
		status             int
	}{
		{"GET", "/other.html", "", 404},
		{"GET", "/api", "", 404},
		{"POST", "/", "", 405},
		{"PUT", "/", "", 405},
		{"GET", "/", "example", 400},
	} {
		w := httptest.NewRecorder()
		r := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
		serveSite(w, r)
		if w.Code != tc.status {
			t.Errorf("%s %s: got %d, want %d", tc.method, tc.path, w.Code, tc.status)
		}
	}
}

func TestRedirect(t *testing.T) {
	handler := redirectHTTPS("192.0.2.1")
	for _, method := range []string{http.MethodGet, http.MethodHead} {
		w := httptest.NewRecorder()
		r := httptest.NewRequest(method, "/docs%20here?lang=zh", nil)
		r.Host = "other.example"
		handler.ServeHTTP(w, r)
		if w.Code != 308 || w.Header().Get("Location") != "https://192.0.2.1/docs%20here?lang=zh" {
			t.Fatalf("redirect: %d %q", w.Code, w.Header().Get("Location"))
		}
	}
	w := httptest.NewRecorder()
	handler.ServeHTTP(w, httptest.NewRequest(http.MethodPost, "/", nil))
	if w.Code != 405 {
		t.Fatalf("unexpected method status: %d", w.Code)
	}
}
